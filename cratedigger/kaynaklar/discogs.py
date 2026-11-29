"""Stil+etiket kesişiminde koleksiyon sahipliği sayısına göre keşif."""
from collections import Counter
import re
from ..puan import normalize

BASE = 'https://api.discogs.com'


def clean(name):
    return re.sub(r'\s+\(\d+\)$', '', name).strip()


class Discogs:
    code = 'DC'

    def __init__(self, http, token, mb):
        self.http, self.mb = http, mb
        self.headers = {'Authorization': f'Discogs token={token}'}

    def get(self, path, **params):
        return self.http.get(BASE + path, params, self.headers)

    def candidates(self, seed):
        return [{'name': r['name'], 'mbid': r['mbid']} for r in self.scored(seed)]

    def scored(self, seed):
        releases = self.get('/database/search', artist=seed['name'], type='release',
                            per_page=20).get('results', [])
        pairs = Counter((style, label) for r in releases for style in r.get('style', [])
                        for label in r.get('label', []) if label != 'Not On Label')
        names = Counter()
        # Tur maliyetini sınırlamak için en sık üç stil+etiket çifti, ilk 50 sonuç.
        for (style, label), _ in pairs.most_common(3):
            rows = self.get('/database/search', type='release', style=style, label=label,
                            per_page=50).get('results', [])
            rows.sort(key=lambda r: (-r.get('community', {}).get('have', 0), r.get('id', 0)))
            for row in rows[:10]:
                # Arama başlığını '-' üzerinden bölmek yerine gerçek artist credit alınır.
                detail = self.get(f"/releases/{int(row['id'])}")
                for artist in detail.get('artists', []):
                    name = clean(artist['name'])
                    if normalize(name) not in {normalize(seed['name']), 'various', 'various artists'}:
                        names[name] += 1 + row.get('community', {}).get('have', 0)
        result = []
        top = max(names.values(), default=0)
        for name, count in names.most_common(30):
            resolved = self.mb.resolve(name)
            if resolved:
                # Katkı: liste içindeki en yüksek ağırlığa göre 0–1.
                result.append({**resolved, 'score': count / top if top else 1.0})
        return result
