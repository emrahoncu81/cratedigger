import argparse
import fcntl
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from uuid import UUID

from . import geribildirim, notyaz
from .http import Http, detail
from .kaynaklar.discogs import Discogs
from .kaynaklar.listenbrainz import ListenBrainz
from .kaynaklar.musicbrainz import MusicBrainz
from .kaynaklar import populerlik
from .navidrome import Navidrome
from .onbellek import Onbellek
from .puan import Aday, normalize, rank, select

LOG = logging.getLogger('cratedigger')
ALGORITHM = 'session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30'


def valid_mbid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError):
        return None


def clean(name):
    return ' '.join(str(name).split())


def discover(owned, sources, mb, cache, unmatched_names=None):
    candidates, used, unmatched, errors = {}, set(), 0, 0
    total, from_cache = len(owned), 0
    for index, seed in enumerate(owned, 1):
        if index > 1 and (index - 1) % 25 == 0:
            LOG.info('%d/%d sanatçı, önbellekten %d', index - 1, total, from_cache)
        if not valid_mbid(seed.get('mbid')):
            try:
                resolved = mb.resolve(seed['name'])
            except Exception as error:
                LOG.warning('MB hatası: sanatçı=%s, %s', clean(seed['name']), detail(error))
                resolved = None
                errors += 1
            if not resolved or not valid_mbid(resolved.get('mbid')):
                unmatched += 1
                if unmatched_names is not None:
                    unmatched_names.append(seed['name'])
                continue
            seed['mbid'] = resolved['mbid']
        else:
            seed['mbid'] = valid_mbid(seed['mbid'])
        all_cached = True
        for source in sources:
            try:
                # Tam modül sonucu (0–1 katkı ile) saklanır; başarısız çağrı cache'e alınmaz.
                key = f'source-v2:{source.code}:{seed["mbid"]}'
                if source.code == 'LB':
                    key += ':' + source.algorithm
                hit, rows = cache.get(key)
                if not hit:
                    all_cached = False
                    rows = source.scored(seed)
                    cache.set(key, rows)
                used.add(source.code)
                for row in rows:
                    mbid = valid_mbid(row.get('mbid'))
                    if mbid and row.get('name'):
                        candidate = candidates.setdefault(mbid, Aday(row['name'], mbid))
                        candidate.add(seed, source.code, row.get('score', 1.0))
            except Exception as error:
                # requests istisnaları tam URL/token içerebilir: yalnız kod/sınıf adı yazılır.
                all_cached = False
                LOG.warning('%s hatası: sanatçı=%s, %s', source.code, clean(seed['name']), detail(error))
                errors += 1
        from_cache += all_cached
    if total:
        LOG.info('%d/%d sanatçı, önbellekten %d', total, total, from_cache)
    # Aynı normal ada sahip ayrı MBID sonuçları bir adayda birleştirilir.
    unique = {}
    owned_mbids = {s.get('mbid') for s in owned}
    for candidate in candidates.values():
        key = normalize(candidate.name)
        if key not in unique:
            unique[key] = candidate
        else:
            existing = unique[key]
            if candidate.mbid in owned_mbids:
                existing.mbid = candidate.mbid
            existing.merge(candidate)
    return list(unique.values()), used, unmatched, errors


def run(http, cache, env, dry=False):
    root = env.get('OBSIDIAN_DIR', '/obsidian')
    excluded = geribildirim.read(root, cache)
    try:
        owned, albums = Navidrome(http, env['NAVIDROME_URL'], env['NAVIDROME_USER'],
                                 env['NAVIDROME_PASS']).library()
    except Exception as error:
        LOG.error('Navidrome hatası: sanatçı=—, %s', detail(error))
        raise
    mb = MusicBrainz(http)
    sources = [ListenBrainz(http, env.get('LISTENBRAINZ_ALGORITHM', ALGORITHM)), mb]
    discogs = bool(env.get('DISCOGS_TOKEN'))
    if discogs:
        sources.append(Discogs(http, env['DISCOGS_TOKEN'], mb))
    else:
        LOG.info('Discogs token yok: modül atlandı')
    unmatched_names = []
    candidates, used, unmatched, errors = discover(owned, sources, mb, cache, unmatched_names)
    ordered, removed = rank(candidates, owned, excluded)
    counts = populerlik.fetch(http, cache, [a.mbid for a in ordered])
    if counts is not None:
        for candidate in ordered:
            candidate.users = counts.get(candidate.mbid, 0)
    selected = select(ordered, discogs)
    for candidate in selected:
        try:
            candidate.album = mb.album(candidate.mbid)
        except Exception as error:
            LOG.warning('MB hatası: sanatçı=%s, %s (albüm)', clean(candidate.name), detail(error))
            errors += 1
    penalty_note = 'uygulandı' if counts is not None else 'uygulanamadı (API hatası)'
    summary = (f'Arşiv: {len(owned)} sanatçı, {albums} albüm. '
               f'Kullanılan kaynaklar: {"+".join(sorted(used)) or "yok"} '
               '(LB: ListenBrainz, MB: MusicBrainz, DC: Discogs). '
               f'Aday: {len(candidates)}; elenen: {removed}; eşleşmeyen arşiv sanatçısı: {unmatched}. '
               f'Popülerlik cezası: {penalty_note}. '
               f'Seçilen: {len(selected)}; kaynak/kimlik/albüm hatası: {errors}.')
    if len(selected) < 30:
        summary += ' Eleme sonrası 30 adaya ulaşılamadı; bulunanların tamamı listelendi.'
    if not used and owned:
        summary += ' Kaynaklardan sonuç alınamadı; günlük ve bağlantı ayarlarını kontrol edin.'
    if dry:
        print('Kuru tur — not ve MOC yazılmadı.\n' + summary)
    else:
        path = notyaz.write(root, selected, summary, unmatched=unmatched_names, discogs=discogs)
        print(f'Not yazıldı: {path}\n{summary}')
    LOG.info(summary)
    return selected


def main():
    parser = argparse.ArgumentParser(description='Kural tabanlı müzik keşfi; bir tur çalışıp çıkar.')
    parser.add_argument('--kuru', action='store_true', help='Not/MOC yazmadan özet göster')
    args = parser.parse_args()
    data = Path(os.environ.get('DATA_DIR', '/data'))
    data.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(data / 'cratedigger.log', maxBytes=1_000_000,
                                  backupCount=2, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format='%(asctime)s %(levelname)s %(message)s')
    required = ('NAVIDROME_URL', 'NAVIDROME_USER', 'NAVIDROME_PASS', 'CRATEDIGGER_EPOSTA')
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        print('Eksik ortam değişkenleri: ' + ', '.join(missing), file=sys.stderr)
        return 1
    with open(data / 'cratedigger.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Başka bir tur çalışıyor.', file=sys.stderr)
            return 1
        cache = Onbellek(data / 'cratedigger.sqlite')
        try:
            run(Http(cache, os.environ['CRATEDIGGER_EPOSTA']), cache, os.environ, args.kuru)
        except Exception as error:
            LOG.error('Tur tamamlanamadı: %s', detail(error))
            print('Tur tamamlanamadı; ayarları, klasör izinlerini ve günlüğü kontrol edin.', file=sys.stderr)
            return 1
        finally:
            cache.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
