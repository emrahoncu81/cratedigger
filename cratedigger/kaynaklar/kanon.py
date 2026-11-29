"""2026-11-29 belge + tek gerçek isteğin sonucu; b: MB 503, bu tur kapalı.
Yeniden doğrulandığında TURKISH_ENABLED açılabilir; alt kaynak hataları turu durdurmaz.
"""
import logging
from . import populerlik
from ..http import detail

SITEWIDE_ENABLED = True
TURKISH_ENABLED = False
SIMILAR_ENABLED = True
# API sayfa üst sınırı 1000; burada sitewide ilk 1000 albüm örneklenir.
SITEWIDE_LIMIT = 1000
LOG = logging.getLogger('cratedigger')


def sitewide(http):
    data = http.get('https://api.listenbrainz.org/1/stats/sitewide/release-groups',
                    {'range': 'all_time', 'count': SITEWIDE_LIMIT, 'offset': 0})
    rows = data['payload']['release_groups']
    if not isinstance(rows, list) or any(not r.get('release_group_mbid') for r in rows):
        raise ValueError('sitewide biçimi değişti')
    return rows


def artists(mb, http, cache):
    rows = mb.turkish_artists()
    counts = populerlik.fetch(http, cache, [a['id'] for a in rows])
    if counts is None:
        raise ValueError('popülerlik alınamadı')
    return sorted(rows, key=lambda a: (-counts.get(a['id'], 0), a['id']))[:600]


def safe(label, function):
    try:
        return function()
    except Exception as error:
        LOG.warning('Kanon %s kapatıldı: %s', label, detail(error))
        return []
