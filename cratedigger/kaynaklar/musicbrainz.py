import re

BASE = 'https://musicbrainz.org/ws/2'
# Yalnız üyelik (iki yön) ve iş birliği; is person/legal name, supporting musician,
# tribute vb. ilişkiler aday üretmez.
RELATIONS = {'member of band', 'collaboration'}
ALBUM_PAGES = 10


class MusicBrainz:
    code = 'MB'

    def __init__(self, http):
        self.http = http

    def resolve(self, name):
        # Lucene sorgusundaki özel karakterler sanatçı adının parçasıdır.
        escaped = re.sub(r'([+\-!(){}\[\]^"~*?:\\/&|])', r'\\\1', name)
        rows = self.http.get(f'{BASE}/artist', {
            'query': f'artist:"{escaped}"', 'fmt': 'json', 'limit': 5}).get('artists', [])
        best = max(rows, key=lambda x: int(x.get('score', 0)), default=None)
        return {'name': best['name'], 'mbid': best['id']} if best and int(best.get('score', 0)) >= 90 else None

    def scored(self, seed):
        data = self.http.get(f"{BASE}/artist/{seed['mbid']}",
                             {'inc': 'artist-rels', 'fmt': 'json'})
        result, seen = [], set()
        for r in data.get('relations', []):
            target = r.get('artist') or {}
            # Yön (forward/backward) fark etmez; hedef türü artist olmalıdır.
            if (r.get('type') in RELATIONS and r.get('target-type', 'artist') == 'artist'
                    and target.get('id') and target.get('name')
                    and target['id'] != seed['mbid'] and target['id'] not in seen):
                seen.add(target['id'])
                result.append({'name': target['name'], 'mbid': target['id'], 'score': 1.0})
        return result

    def candidates(self, seed):
        return [{'name': r['name'], 'mbid': r['mbid']} for r in self.scored(seed)]

    def album(self, mbid):
        """Resmî yayını olan, ikincil tipsiz Album release-group'larından en çok yayınlı olan."""
        offset, groups = 0, {}
        for _ in range(ALBUM_PAGES):
            data = self.http.get(f'{BASE}/release', {
                'artist': mbid, 'inc': 'release-groups', 'status': 'official',
                'type': 'album', 'fmt': 'json', 'limit': 100, 'offset': offset})
            page = data.get('releases', [])
            for release in page:
                group = release.get('release-group') or {}
                if (release.get('status') == 'Official' and group.get('id')
                        and group.get('primary-type') == 'Album' and not group.get('secondary-types')):
                    entry = groups.setdefault(group['id'], [group, 0])
                    entry[1] += 1
            offset += len(page)
            if not page or offset >= data.get('release-count', offset):
                break
        if not groups:
            return '—'
        group, _ = min(groups.values(), key=lambda g: (
            -g[1], g[0].get('first-release-date') or '9999', g[0].get('title', '')))
        year = (group.get('first-release-date') or '')[:4]
        return f"{group['title']} ({year})" if year else group['title']

    def artist(self, mbid):
        return self.http.get(f'{BASE}/artist/{mbid}', {'fmt': 'json'})

    def albums(self, mbid):
        """Tüm sayfalar; yalnız Official, secondary-types boş Album."""
        offset, groups = 0, {}
        while True:
            data = self.http.get(f'{BASE}/release', {'artist': mbid, 'inc': 'release-groups',
                'status': 'official', 'type': 'album', 'fmt': 'json', 'limit': 100, 'offset': offset})
            page = data.get('releases', [])
            for release in page:
                group = release.get('release-group') or {}
                if (release.get('status') == 'Official' and group.get('id')
                    and group.get('primary-type') == 'Album' and not group.get('secondary-types')):
                    entry = groups.setdefault(group['id'], {**group, 'releases': []})
                    entry['releases'].append(release['id'])
            offset += len(page)
            if not page or offset >= data.get('release-count', offset):
                break
        return list(groups.values())

    def group(self, mbid):
        data = self.http.get(f'{BASE}/release-group/{mbid}', {'inc': 'url-rels+artist-credits', 'fmt': 'json'})
        if data.get('primary-type') != 'Album' or data.get('secondary-types'):
            return None
        releases = self.http.get(f'{BASE}/release', {'release-group': mbid,
            'status': 'official', 'limit': 100, 'fmt': 'json'}).get('releases', [])
        official = [r['id'] for r in releases if r.get('status') == 'Official']
        return {**data, 'releases': official} if official else None

    def turkish_artists(self):
        offset, rows = 0, {}
        while True:
            data = self.http.get(f'{BASE}/artist', {'query': 'country:TR',
                'fmt': 'json', 'limit': 100, 'offset': offset})
            page = data['artists']
            for artist in page:
                if artist.get('country') == 'TR':
                    rows[artist['id']] = artist
            offset += len(page)
            if not page or offset >= data.get('count', offset):
                break
        return list(rows.values())
