class ListenBrainz:
    code = 'LB'

    def __init__(self, http, algorithm):
        self.http, self.algorithm = http, algorithm

    def candidates(self, seed):
        data = self.http.get('https://labs.api.listenbrainz.org/similar-artists/json', {
            'artist_mbids': seed['mbid'], 'algorithm': self.algorithm})
        if not isinstance(data, list):
            raise ValueError('ListenBrainz yanıt biçimi değişti')
        return [{'name': r['name'], 'mbid': r['artist_mbid']} for r in data
                if r.get('name') and r.get('artist_mbid') and r['artist_mbid'] != seed['mbid']]
