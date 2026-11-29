"""API'den bağımsız albüm elemesi, kalite ve on yıl dağıtımı."""
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from .puan import normalize

SPLIT = re.compile(r' & | and | ve |, | feat\. | ft\. | x | with | / ', re.I)


def parts(name):
    return [p.strip() for p in SPLIT.split(name) if p.strip()]


def reasons(candidate):
    result, seen = [], set()
    for seed in candidate.top_seeds(len(candidate.seeds)):
        name = (parts(seed['name']) or [seed['name']])[0]
        if normalize(name) not in seen:
            result.append(name)
            seen.add(normalize(name))
        if len(result) == 3:
            break
    return ', '.join(result)


def personal_allowed(name, mbid, owned, rejected):
    names = {normalize(a['name']) for a in owned}
    return (normalize(name) not in names | rejected
            and mbid not in {a.get('mbid') for a in owned if a.get('mbid')}
            and not all(normalize(p) in names for p in parts(name)))


def domestic(artist, release):
    area = artist.get('area') or {}
    return (artist.get('country') == 'TR' or 'TR' in area.get('iso-3166-1-codes', [])
            or normalize(area.get('name', '')) in {'turkey', 'turkiye'}
            or release.get('country') == 'Turkey')


def quality(average, votes, minimum, prior=3.8, have=0, want=0):
    bayes = (votes * average + minimum * prior) / (votes + minimum)
    bonus = min(0.25, 0.05 * math.log10(1 + max(0, have) + max(0, want)))
    return bayes + bonus


@dataclass
class Album:
    mbid: str
    title: str
    artist: str
    artist_id: str
    year: int
    master: int
    average: float
    votes: int
    local: bool = False
    have: int = 0
    want: int = 0
    styles: list = field(default_factory=list)
    releases: list = field(default_factory=list)
    score: float = 0.0
    personal: float = 0.0
    reason: str = ''
    owned_artist: bool = False

    @property
    def decade(self):
        return self.year // 10 * 10


def owned_album(album, inventory):
    for row in inventory:
        ids = {row.get(k) for k in ('musicBrainzId', 'musicBrainzReleaseGroupId', 'releaseGroupMbid')}
        ids.discard(None)
        ids.discard('')
        if ids:
            if ids & {album.mbid, *album.releases}:
                return True
        elif (normalize(row.get('artist', '')) == normalize(album.artist)
              and normalize(row.get('name', row.get('title', ''))) == normalize(album.title)):
            return True
    return False


def distribute(pool, quota, decades, cap=5):
    """Eşit ilk paylar; boş pay komşulara, eşit uzaklıkta sonrakiye aktarılır."""
    counts, selected = Counter(), []
    remaining = sorted(pool, key=lambda a: (-a.score, a.mbid))
    targets = {d: quota // len(decades) + (i < quota % len(decades)) for i, d in enumerate(decades)}
    missing = {}

    def take(decade, number):
        taken = 0
        for a in remaining[:]:
            if taken >= number:
                break
            if a.decade == decade and counts[a.artist_id] < cap:
                remaining.remove(a)
                selected.append(a)
                counts[a.artist_id] += 1
                taken += 1
        return taken

    for d in decades:
        missing[d] = targets[d] - take(d, targets[d])
    initial = missing.copy()
    for d in decades:
        for neighbor in sorted((n for n in decades if n != d), key=lambda n: (abs(n-d), -n)):
            missing[d] -= take(neighbor, missing[d])
            if not missing[d]:
                break
    return sorted(selected, key=lambda a: (a.decade, -a.score, a.mbid)), initial, missing


def select(pool, cfg, local, owned, rejected, blocked, inventory, prior=None, today=None):
    today = today or date.today()
    prefix = 'YERLI' if local else 'YABANCI'
    minimum, threshold = cfg[prefix+'_MIN_OY'], cfg[prefix+'_ESIK']
    stats = Counter()
    eligible = []
    for a in pool:
        if a.local != local:
            continue
        stats['havuz'] += 1
        a.score = quality(a.average, a.votes, minimum, prior if prior is not None else 3.8, a.have, a.want)
        if a.votes < minimum or a.score < threshold:
            stats['esik'] += 1
        elif owned_album(a, inventory):
            stats['sahip'] += 1
        elif a.mbid in blocked:
            stats['bekletilen'] += 1
        elif cfg['DEKAD_BASLANGIC'] <= a.year <= today.year:
            eligible.append(a)
    # Bir sanatçının daha düşük kaliteli albümü daha yüksek olanın yerini alamaz.
    counts = Counter()
    capped = []
    for a in sorted(eligible, key=lambda a: (-a.score, a.mbid)):
        if counts[a.artist_id] < cfg['SANATCI_BASINA_EN_FAZLA']:
            capped.append(a)
            counts[a.artist_id] += 1
    decades = list(range(cfg['DEKAD_BASLANGIC'], today.year // 10 * 10 + 1, 10))
    canon, initial, missing = distribute(capped, cfg[prefix+'_KANON'], decades, cfg['SANATCI_BASINA_EN_FAZLA'])
    used = {a.mbid for a in canon}
    personal = [a for a in capped if a.mbid not in used and a.personal > 0
                and personal_allowed(a.artist, a.artist_id, owned, rejected)]
    personal.sort(key=lambda a: (-a.personal * a.score, a.mbid))
    personal = personal[:cfg[prefix+'_SENIN']]
    stats['senin_eksik'] = cfg[prefix+'_SENIN'] - len(personal)
    return canon, personal, stats, initial, missing
