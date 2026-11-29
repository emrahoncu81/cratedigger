"""Yeniden başlatılabilir albüm turu; her tamamlanan albüm SQLite'a işlenir."""
import logging
from dataclasses import asdict
from datetime import date

from . import album, ayarlar, geribildirim, notyaz
from .http import detail
from .kaynaklar import kanon, populerlik
from .kaynaklar.discogs import Discogs
from .kaynaklar.listenbrainz import ListenBrainz
from .kaynaklar.musicbrainz import MusicBrainz
from .navidrome import Navidrome
from .puan import normalize

LOG = logging.getLogger('cratedigger')


def acquire(mbid, mb, dc, cache):
    key = 'album-v2:' + mbid
    hit, data = cache.get(key)
    if hit:
        return album.Album(**data) if data else None
    group = mb.group(mbid)
    if group is None:
        cache.set(key, None)
        return None
    credits = [c for c in group.get('artist-credit', []) if c.get('artist')]
    if not credits:
        raise ValueError('sanatçı kredisi yok')
    name = ''.join(c.get('name', c['artist']['name']) + c.get('joinphrase', '') for c in credits)
    artist_id = credits[0]['artist']['id']
    try:
        year = int(group.get('first-release-date', '')[:4])
    except (ValueError, TypeError):
        cache.set(key, None)
        return None
    match = dc.album(group, name)
    if match is None:
        cache.set('unmatched-discogs-v2:' + mbid, True)
        cache.set(key, None)
        return None
    master, release = match
    try:
        artist = mb.artist(artist_id)
    except Exception as error:
        LOG.warning('MB sanatçı ülkesi belirsiz: %s', detail(error))
        artist = {}
    community = release.get('community') or {}
    rating = community.get('rating') or {}
    result = album.Album(mbid, group['title'], name, artist_id, year, master,
        float(rating.get('average') or 0), int(rating.get('count') or 0),
        album.domestic(artist, release), int(community.get('have') or 0),
        int(community.get('want') or 0), release.get('styles', []), group['releases'])
    cache.set(key, asdict(result))
    cache.set('unmatched-discogs-v2:' + mbid, False)
    return result


def inventory_groups(inventory, mb):
    for row in inventory:
        mbid = row.get('musicBrainzId')
        if not mbid or row.get('musicBrainzReleaseGroupId') or row.get('releaseGroupMbid'):
            continue
        try:
            release = mb.http.get(f'https://musicbrainz.org/ws/2/release/{mbid}', {'fmt': 'json'})
            row['releaseGroupMbid'] = release.get('release-group', {}).get('id')
        except Exception as error:
            LOG.warning('MB arşiv albüm kimliği: %s', detail(error))


def run(http, cache, env, dry=False):
    from .__main__ import ALGORITHM, discover
    cfg = ayarlar.read(env)
    root, today = env.get('OBSIDIAN_DIR', '/obsidian'), date.today()
    rejected = geribildirim.read_albums(root, cache)
    nav = Navidrome(http, env['NAVIDROME_URL'], env['NAVIDROME_USER'], env['NAVIDROME_PASS'])
    owned, album_count = nav.library()
    mb = MusicBrainz(http)
    inventory_groups(nav.albums, mb)
    sources = []
    if kanon.SIMILAR_ENABLED:
        sources.append(ListenBrainz(http, env.get('LISTENBRAINZ_ALGORITHM', ALGORITHM), cfg['BENZER_SAYISI']))
    if cfg['MB_ILISKI']:
        sources.append(mb)
    unmatched_names = []
    candidates, used, unmatched, errors = discover(owned, sources, mb, cache, unmatched_names)
    counts = populerlik.fetch(http, cache, [a.mbid for a in candidates])
    for a in candidates:
        if counts is not None:
            a.users = counts.get(a.mbid, 0)
    allowed = [a for a in candidates if album.personal_allowed(a.name, a.mbid, owned, rejected)]
    best = max((a.score for a in allowed), default=1)
    personal = {a.mbid: (a.score / best, album.reasons(a)) for a in allowed}
    pool_ids = set()
    if kanon.SITEWIDE_ENABLED:
        rows = kanon.safe('a/sitewide', lambda: kanon.sitewide(http))
        pool_ids.update(r['release_group_mbid'] for r in rows)
    artists = {a.mbid for a in candidates}
    if kanon.TURKISH_ENABLED:
        rows = kanon.safe('b/TR', lambda: kanon.artists(mb, http, cache))
        artists.update(a['id'] for a in rows)
    for artist in sorted(artists):
        try:
            pool_ids.update(g['id'] for g in mb.albums(artist))
        except Exception as error:
            errors += 1
            LOG.warning('MB albüm havuzu: %s', detail(error))
    token = env.get('DISCOGS_TOKEN')
    if not token:
        LOG.warning('DISCOGS_TOKEN yok; kalite doğrulanamadığı için albüm önerilmez')
    dc = Discogs(http, token, mb) if token else None
    pool, unmatched_dc = [], 0
    owned_names = {normalize(a['name']) for a in owned}
    owned_ids = {a.get('mbid') for a in owned if a.get('mbid')}
    for i, mbid in enumerate(sorted(pool_ids), 1):
        if dc:
            try:
                a = acquire(mbid, mb, dc, cache)
                if a:
                    a.personal, a.reason = personal.get(a.artist_id, (0, ''))
                    a.owned_artist = normalize(a.artist) in owned_names or a.artist_id in owned_ids
                    pool.append(a)
                hit, failed = cache.get('unmatched-discogs-v2:' + mbid)
                unmatched_dc += bool(hit and failed)
            except Exception as error:
                errors += 1
                LOG.warning('Albüm %s: %s', mbid, detail(error))
        if i % 50 == 0:
            LOG.info('%d/%d albüm, eşleşen %d, Discogs eşleşmeyen %d', i, len(pool_ids), len(pool), unmatched_dc)
    blocked = cache.blocked_albums(today, cfg['BEKLETME_AY'])
    decades = list(range(cfg['DEKAD_BASLANGIC'], today.year // 10 * 10 + 1, 10))
    results = []
    for local in (False, True):
        canon, yours, stats, initial, missing = album.select(pool, cfg, local, owned, rejected,
            blocked, nav.albums, cache.album_prior(local), today)
        summary = (f'Arşiv: {len(owned)} sanatçı, {album_count} albüm. '
            f'Havuz: {stats["havuz"]} eşleşen albüm (toplam {len(pool_ids)} release-group). '
            f'Eşik altı elenen: {stats["esik"]}; Discogs eşleşmeyen (tüm havuz): {unmatched_dc}; '
            f'sahip olunan elenen: {stats["sahip"]}; bekletilen/kalıcı elenen: {stats["bekletilen"]}. '
            f'Popülerlik cezası: {"uygulandı" if counts is not None else "uygulanamadı"}; kaynak hatası: {errors}. '
            'Kanon ilk pay eksikleri: ' + ', '.join(f'{d}: {n}' for d, n in initial.items()) + '. '
            'Aktarım sonrası kota eksiği (kaynak on yıl): ' + ', '.join(f'{d}: {n}' for d, n in missing.items()) + '. '
            f'Senin için kota eksiği: {stats["senin_eksik"]}. '
            f'Kanon kaynakları: a={"açık" if kanon.SITEWIDE_ENABLED else "kapalı"}, '
            f'b={"açık" if kanon.TURKISH_ENABLED else "kapalı (doğrulamada MB 503)"}, '
            f'c={"açık" if kanon.SIMILAR_ENABLED else "kapalı"}.')
        if dry:
            print('Kuru tur — ' + ('yerli' if local else 'yabancı') + '\n' + summary)
        else:
            path = notyaz.write_albums(root, canon, yours, summary, local, decades,
                today, unmatched_names, cache)
            print(f'Not yazıldı: {path}\n{summary}')
        LOG.info(summary)
        results.extend(canon + yours)
    return results
