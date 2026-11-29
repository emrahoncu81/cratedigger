"""ListenBrainz popülerlik API'si: aday başına toplam dinleyici sayısı (90 gün önbellek)."""
import logging

from ..http import detail

LOG = logging.getLogger('cratedigger')
URL = 'https://api.listenbrainz.org/1/popularity/artist'
BATCH = 100


def fetch(http, cache, mbids):
    """mbid -> total_user_count; başarısızlıkta None (ceza uygulanmaz, tek WARNING)."""
    counts, missing = {}, []
    for mbid in dict.fromkeys(mbids):
        hit, value = cache.get(f'popularity-v1:{mbid}')
        if hit:
            counts[mbid] = value
        else:
            missing.append(mbid)
    try:
        for start in range(0, len(missing), BATCH):
            batch = missing[start:start + BATCH]
            data = http.post(URL, {'artist_mbids': batch})
            if not isinstance(data, list):
                raise ValueError('popülerlik yanıt biçimi değişti')
            wanted = set(batch)
            for row in data:
                if not isinstance(row, dict) or 'total_user_count' not in row:
                    raise ValueError('popülerlik yanıt biçimi değişti')
                mbid = row.get('artist_mbid')
                if mbid in wanted:
                    value = int(row['total_user_count'] or 0)
                    cache.set(f'popularity-v1:{mbid}', value)
                    counts[mbid] = value
    except Exception as error:
        LOG.warning('LB popülerlik hatası: sanatçı=—, %s; ceza uygulanmadı', detail(error))
        return None
    return counts
