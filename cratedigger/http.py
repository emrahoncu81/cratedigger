"""Ortak zamanlayıcı: cache isabetleri kota tüketmez; hata metni sır sızdırmaz."""
import hashlib
import json
import time
from urllib.parse import urlsplit

import requests


class ApiHatasi(RuntimeError):
    pass


class Http:
    def __init__(self, cache, email, session=None):
        self.cache = cache
        self.session = session or requests.Session()
        self.ua = f"cratedigger/0.1 ( {email} )"
        self.last = {}

    def get(self, url, params=None, headers=None, cached=True):
        params = params or {}
        # Auth başlıkları, kullanıcı ve Subsonic tokenları cache anahtarına yazılmaz.
        key = hashlib.sha256(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
        if cached:
            hit, value = self.cache.get(key)
            if hit:
                return value
        host = urlsplit(url).hostname
        interval = 1.0 if host in {"musicbrainz.org", "api.discogs.com"} else 0.0
        for attempt in range(3):
            time.sleep(max(0, self.last.get(host, 0) + interval - time.monotonic()))
            self.last[host] = time.monotonic()
            try:
                response = self.session.get(url, params=params,
                    headers={"User-Agent": self.ua, **(headers or {})}, timeout=(10, 40))
                retry = response.status_code == 429 or response.status_code >= 500
                if retry:
                    if attempt == 2:
                        raise ApiHatasi("HTTP: üç deneme başarısız")
                    delay = 2 ** attempt
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        delay = max(delay, int(retry_after))
                    time.sleep(delay)
                    continue
                if not 200 <= response.status_code < 300:
                    raise ApiHatasi(f"HTTP durum {response.status_code}")
                value = response.json()
                if cached:
                    self.cache.set(key, value)
                return value
            except (requests.RequestException, ValueError):
                if attempt == 2:
                    raise ApiHatasi("HTTP bağlantı/JSON hatası") from None
                time.sleep(2 ** attempt)
        raise ApiHatasi("HTTP başarısız")
