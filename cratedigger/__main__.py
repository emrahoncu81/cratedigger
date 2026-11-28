import argparse
import fcntl
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from uuid import UUID

from . import geribildirim, notyaz
from .http import Http
from .kaynaklar.discogs import Discogs
from .kaynaklar.listenbrainz import ListenBrainz
from .kaynaklar.musicbrainz import MusicBrainz
from .navidrome import Navidrome
from .onbellek import Onbellek
from .puan import Aday, normalize, rank

LOG = logging.getLogger('cratedigger')
ALGORITHM = 'session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30'


def valid_mbid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError):
        return None


def discover(owned, sources, mb, cache):
    candidates, used, unmatched, errors = {}, set(), 0, 0
    for seed in owned:
        if not valid_mbid(seed.get('mbid')):
            try:
                resolved = mb.resolve(seed['name'])
            except Exception as error:
                LOG.warning('Kimlik sorgusu başarısız: %s', type(error).__name__)
                resolved = None
                errors += 1
            if not resolved or not valid_mbid(resolved.get('mbid')):
                unmatched += 1
                continue
            seed['mbid'] = resolved['mbid']
        else:
            seed['mbid'] = valid_mbid(seed['mbid'])
        for source in sources:
            try:
                # Tam modül sonucu da saklanır; başarısız çağrı cache'e alınmaz.
                key = f'source-v1:{source.code}:{seed["mbid"]}'
                if source.code == 'LB':
                    key += ':' + source.algorithm
                hit, rows = cache.get(key)
                if not hit:
                    rows = source.candidates(seed)
                    cache.set(key, rows)
                used.add(source.code)
                for row in rows:
                    mbid = valid_mbid(row.get('mbid'))
                    if mbid and row.get('name'):
                        candidate = candidates.setdefault(mbid, Aday(row['name'], mbid))
                        candidate.add(seed, source.code)
            except Exception as error:
                # requests istisnaları tam URL/token içerebilir: yalnız sınıf adı yazılır.
                LOG.warning('Kaynak %s başarısız: %s', source.code, type(error).__name__)
                errors += 1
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
            existing.seeds.update(candidate.seeds)
            for code, seeds in candidate.sources.items():
                existing.sources.setdefault(code, set()).update(seeds)
    return list(unique.values()), used, unmatched, errors


def run(http, cache, env, dry=False):
    root = env.get('OBSIDIAN_DIR', '/obsidian')
    excluded = geribildirim.read(root, cache)
    owned, albums = Navidrome(http, env['NAVIDROME_URL'], env['NAVIDROME_USER'],
                             env['NAVIDROME_PASS']).library()
    mb = MusicBrainz(http)
    sources = [ListenBrainz(http, env.get('LISTENBRAINZ_ALGORITHM', ALGORITHM)), mb]
    if env.get('DISCOGS_TOKEN'):
        sources.append(Discogs(http, env['DISCOGS_TOKEN'], mb))
    else:
        LOG.info('Discogs token yok: modül atlandı')
    candidates, used, unmatched, errors = discover(owned, sources, mb, cache)
    ordered, removed = rank(candidates, owned, excluded)
    selected = ordered[:50]
    for candidate in selected:
        try:
            candidate.album = mb.album(candidate.mbid)
        except Exception as error:
            LOG.warning('Albüm sorgusu başarısız: %s', type(error).__name__)
            errors += 1
    summary = (f'Arşiv: {len(owned)} sanatçı, {albums} albüm. '
               f'Kullanılan kaynaklar: {"+".join(sorted(used)) or "yok"} '
               '(LB: ListenBrainz, MB: MusicBrainz, DC: Discogs). '
               f'Aday: {len(candidates)}; elenen: {removed}; eşleşmeyen arşiv sanatçısı: {unmatched}. '
               f'Seçilen: {len(selected)}; kaynak/kimlik/albüm hatası: {errors}.')
    if len(selected) < 30:
        summary += ' Eleme sonrası 30 adaya ulaşılamadı; bulunanların tamamı listelendi.'
    if not used and owned:
        summary += ' Kaynaklardan sonuç alınamadı; günlük ve bağlantı ayarlarını kontrol edin.'
    if dry:
        print('Kuru tur — not ve MOC yazılmadı.\n' + summary)
    else:
        path = notyaz.write(root, selected, summary)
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
            LOG.error('Tur tamamlanamadı: %s', type(error).__name__)
            print('Tur tamamlanamadı; ayarları, klasör izinlerini ve günlüğü kontrol edin.', file=sys.stderr)
            return 1
        finally:
            cache.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
