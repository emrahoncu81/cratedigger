import math
import re
import unicodedata
from dataclasses import dataclass, field


def normalize(name):
    value = unicodedata.normalize('NFKD', name.casefold().replace('ı', 'i'))
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return re.sub(r'^the\s+', '', ' '.join(value.split()))


@dataclass
class Aday:
    name: str
    mbid: str
    # Arşiv sanatçısı başına tek albüm ağırlığı; her kaynakta tekrar toplanmaz.
    seeds: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    album: str = 'Bulunamadı'

    def add(self, seed, source):
        key = normalize(seed['name'])
        self.seeds[key] = seed
        self.sources.setdefault(source, set()).add(key)

    @property
    def score(self):
        return len(self.seeds) + 2 * len(self.sources) + sum(
            math.log1p(max(0, s['albums'])) for s in self.seeds.values())

    @property
    def section(self):
        if len(self.sources) >= 2 or len(self.seeds) >= 3:
            return 'Güçlü adaylar'
        if 'DC' in self.sources:
            return 'Stil ve plak şirketi keşfi'
        if 'MB' in self.sources:
            return 'Yan projeler ve ilişkiler'
        return 'Diğer benzerlik adayları'


def rank(candidates, owned, excluded):
    names = {normalize(a['name']) for a in owned} | excluded
    mbids = {a['mbid'] for a in owned if a.get('mbid')}
    kept = [a for a in candidates if normalize(a.name) not in names and a.mbid not in mbids]
    kept.sort(key=lambda a: (-a.score, normalize(a.name), a.mbid))
    return kept, len(candidates) - len(kept)
