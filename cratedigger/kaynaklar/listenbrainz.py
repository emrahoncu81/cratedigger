class ListenBrainz:
    code = 'LB'

    def __init__(self, http, algorithm, limit=20):
        self.http, self.algorithm, self.limit = http, algorithm, limit

    def scored(self, seed):
        """Benzer listenin yalnız ilk limit sonucu; katkı = skor / listedeki en yüksek skor."""
        data = self.http.get('https://labs.api.listenbrainz.org/similar-artists/json', {
            'artist_mbids': seed['mbid'], 'algorithm': self.algorithm})
        if not isinstance(data, list):
            raise ValueError('ListenBrainz yanıt biçimi değişti')
        rows = [r for r in data if r.get('name') and r.get('artist_mbid')
                and r['artist_mbid'] != seed['mbid']]
        rows.sort(key=lambda r: -float(r.get('score') or 0))
        rows = rows[:self.limit]
        top = max((float(r.get('score') or 0) for r in rows), default=0)
        return [{'name': r['name'], 'mbid': r['artist_mbid'],
                 'score': float(r.get('score') or 0) / top if top > 0 else 1.0} for r in rows]

    def candidates(self, seed):
        return [{'name': r['name'], 'mbid': r['mbid']} for r in self.scored(seed)]
