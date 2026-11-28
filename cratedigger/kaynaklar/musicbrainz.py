import re

BASE = 'https://musicbrainz.org/ws/2'
RELATIONS = {'member of band', 'collaboration', 'is person', 'subgroup',
             'supporting musician', 'founder', 'artist rename'}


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

    def candidates(self, seed):
        data = self.http.get(f"{BASE}/artist/{seed['mbid']}",
                             {'inc': 'artist-rels', 'fmt': 'json'})
        return [{'name': r['artist']['name'], 'mbid': r['artist']['id']}
                for r in data.get('relations', [])
                if r.get('type') in RELATIONS and r.get('artist')]

    def album(self, mbid):
        offset, choices = 0, []
        while True:
            data = self.http.get(f'{BASE}/release-group', {
                'artist': mbid, 'type': 'album', 'fmt': 'json', 'limit': 100, 'offset': offset})
            page = data.get('release-groups', [])
            choices.extend(r for r in page if r.get('primary-type') == 'Album'
                           and not r.get('secondary-types') and r.get('first-release-date'))
            offset += len(page)
            if not page or offset >= data.get('release-group-count', len(page)):
                break
        if not choices:
            return 'Bulunamadı'
        first = min(choices, key=lambda r: (r['first-release-date'], r['title']))
        return f"{first['title']} ({first['first-release-date'][:4]})"
