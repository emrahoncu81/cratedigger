import math
import re
import unicodedata
from dataclasses import dataclass, field

SOURCES = ('LB', 'MB', 'DC')
STRONG, RELATED, STYLE, OTHER = ('Güçlü adaylar', 'Yan projeler ve ilişkiler',
                                 'Stil ve plak şirketi keşfi', 'Diğer adaylar')
SECTIONS = (STRONG, RELATED, STYLE, OTHER)
LIMITS = {STRONG: 20, RELATED: 10, STYLE: 10}
TOTAL = 50


def normalize(name):
    value = unicodedata.normalize('NFKD', name.casefold().replace('ı', 'i'))
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return re.sub(r'^the\s+', '', ' '.join(value.split()))


def weight(seed):
    """Arşiv sanatçısı ağırlığı: 1 + log2(1 + albüm)/4, en çok 2."""
    return min(2.0, 1 + math.log2(1 + max(0, int(seed.get('albums') or 0))) / 4)


def penalty(users):
    """Popülerlik cezası bölümü: 1 + log10(1 + dinleyici/1000)."""
    return 1 + math.log10(1 + max(0, users or 0) / 1000)


@dataclass
class Aday:
    name: str
    mbid: str
    seeds: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    # Arşiv sanatçısı -> kaynak -> 0–1 katkı.
    contrib: dict = field(default_factory=dict)
    users: int | None = None
    album: str = '—'
    section: str = OTHER

    def add(self, seed, source, score=1.0):
        key = normalize(seed['name'])
        self.seeds[key] = seed
        self.sources.setdefault(source, set()).add(key)
        per = self.contrib.setdefault(key, {})
        per[source] = max(per.get(source, 0.0), float(score))

    def merge(self, other):
        self.seeds.update(other.seeds)
        for code, seeds in other.sources.items():
            self.sources.setdefault(code, set()).update(seeds)
        for key, per in other.contrib.items():
            mine = self.contrib.setdefault(key, {})
            for code, value in per.items():
                mine[code] = max(mine.get(code, 0.0), value)
        if other.users is not None:
            self.users = max(self.users or 0, other.users)

    @property
    def source_count(self):
        # Yalnız gerçekten farklı ve sonuç vermiş kaynaklar sayılır.
        return sum(1 for code in SOURCES if self.sources.get(code))

    def seed_contribution(self, key):
        per = self.contrib.get(key) or {}
        return weight(self.seeds[key]) * max(per.values(), default=0.0)

    def source_contribution(self, code):
        return sum(weight(self.seeds[key]) * per.get(code, 0.0)
                   for key, per in self.contrib.items())

    def top_seeds(self, limit=3):
        keys = sorted(self.seeds, key=lambda k: (-self.seed_contribution(k), self.seeds[k]['name']))
        return [self.seeds[k] for k in keys[:limit]]

    @property
    def raw_score(self):
        # Bir arşiv sanatçısının katkısı kaynak başına tekrar toplanmaz.
        return sum(self.seed_contribution(k) for k in self.seeds) + 2 * self.source_count

    @property
    def score(self):
        return self.raw_score / penalty(self.users)

    @property
    def strong(self):
        return self.source_count >= 2 or len(self.seeds) >= 3


def order(candidates):
    return sorted(candidates, key=lambda a: (-a.score, normalize(a.name), a.mbid))


def rank(candidates, owned, excluded):
    names = {normalize(a['name']) for a in owned} | excluded
    mbids = {a['mbid'] for a in owned if a.get('mbid')}
    kept = [a for a in candidates if normalize(a.name) not in names and a.mbid not in mbids]
    return order(kept), len(candidates) - len(kept)


def select(candidates, discogs=True, total=TOTAL):
    """Her adayı tek bölüme atar; sıra: bölüm, sonra bölüm içi ölçüt."""
    pool = order(candidates)
    chosen = {STRONG: [a for a in pool if a.strong][:LIMITS[STRONG]]}
    used = {id(a) for a in chosen[STRONG]}
    for section, code in ((RELATED, 'MB'), (STYLE, 'DC')):
        if code == 'DC' and not discogs:
            chosen[section] = []
            continue
        rows = [a for a in pool if id(a) not in used and a.source_contribution(code) > 0]
        rows.sort(key=lambda a: -a.source_contribution(code))  # kararlı: eşitlikte puan sırası
        chosen[section] = rows[:LIMITS[section]]
        used.update(id(a) for a in chosen[section])
    room = max(0, total - len(used))
    chosen[OTHER] = [a for a in pool if id(a) not in used][:room]
    result = []
    for section in SECTIONS:
        for a in chosen[section]:
            a.section = section
            result.append(a)
    return result
