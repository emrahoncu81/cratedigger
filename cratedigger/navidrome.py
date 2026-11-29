import hashlib
import secrets

from .http import ApiHatasi


class Navidrome:
    def __init__(self, http, url, user, password):
        self.http, self.url = http, url.rstrip('/')
        self.user, self.password = user, password

    def call(self, method, **params):
        salt = secrets.token_hex(8)
        data = self.http.get(f"{self.url}/rest/{method}.view", {
            **params, 'u': self.user, 't': hashlib.md5(
                (self.password + salt).encode()).hexdigest(),
            's': salt, 'v': '1.16.1', 'c': 'cratedigger', 'f': 'json',
        }, cached=False).get('subsonic-response', {})
        if data.get('status') != 'ok':
            raise ApiHatasi('Navidrome API başarısız; bağlantı ve hesabı kontrol edin')
        return data

    def library(self):
        artists = [a for index in self.call('getArtists').get('artists', {}).get('index', [])
                   for a in index.get('artist', [])]
        result = []
        for artist in artists:
            # Detay sonucu 90 gün saklanır; albüm sayısı güncel envanterden alınır.
            key = f"navidrome-detail:{self.url}:{self.user}:{artist['id']}"
            hit, detail = self.http.cache.get(key)
            if not hit:
                detail = self.call('getArtist', id=artist['id'])['artist']
                self.http.cache.set(key, detail)
            result.append({'name': artist['name'],
                'mbid': artist.get('musicBrainzId') or detail.get('musicBrainzId'),
                'albums': int(artist.get('albumCount', detail.get('albumCount', 0)))})
        # Albüm toplamı sanatçılar arasında ortak albümleri iki kez saymaz.
        offset, albums = 0, {}
        while True:
            page = self.call('getAlbumList2', type='alphabeticalByName',
                             size=500, offset=offset).get('albumList2', {}).get('album', [])
            albums.update((a['id'], a) for a in page)
            if len(page) < 500:
                break
            offset += len(page)
        self.albums = list(albums.values())
        return result, len(albums)
