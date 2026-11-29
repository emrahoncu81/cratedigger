"""Ortak zamanlayıcı: cache isabetleri kota tüketmez; hata metni sır sızdırmaz."""
import hashlib
import json
import time
from urllib.parse import urlsplit

import requests


class ApiHatasi(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def detail(error):
    """Günlük için güvenli hata özeti: HTTP kodu ya da istisna sınıfı."""
    status = getattr(error, 'status', None)
    return f'HTTP {status}' if status else type(error).__name__


class Http:
    def __init__(self, cache, email, session=None):
        self.cache = cache
        self.session = session or requests.Session()
        self.ua = f"cratedigger/0.1 ( {email} )"
        self.last = {}
        self.blocked_until = {}
        self.discogs_remaining = None

    def get(self, url, params=None, headers=None, cached=True):
        return self.request('get', url, params or {}, headers, cached)

    def post(self, url, body, headers=None):
        """Önbelleksiz JSON POST; sonuç önbelleği çağıran tarafta tutulur."""
        return self.request('post', url, body, headers, False)

    def request(self, method, url, params, headers=None, cached=True):
        # Auth başlıkları, kullanıcı ve Subsonic tokenları cache anahtarına yazılmaz.
        key = hashlib.sha256(json.dumps([url, params], sort_keys=True).encode()).hexdigest()
        if cached:
            hit, value = self.cache.get(key)
            if hit:
                return value
        host = urlsplit(url).hostname
        interval = 1.0 if host in {"musicbrainz.org", "api.discogs.com"} else (0.25 if host and "listenbrainz.org" in host else 0.0)
        for attempt in range(3):
            time.sleep(max(0, max(self.last.get(host, 0) + interval, self.blocked_until.get(host, 0)) - time.monotonic()))
            self.last[host] = time.monotonic()
            try:
                headers_ = {"User-Agent": self.ua, **(headers or {})}
                if method == 'post':
                    response = self.session.post(url, json=params, headers=headers_, timeout=(10, 40))
                else:
                    response = self.session.get(url, params=params, headers=headers_, timeout=(10, 40))
                if host == 'api.discogs.com':
                    remaining = response.headers.get('X-Discogs-Ratelimit-Remaining')
                    if remaining is not None:
                        try:
                            self.discogs_remaining = int(float(remaining))
                            if self.discogs_remaining <= 1:
                                self.blocked_until[host] = time.monotonic() + 60
                        except (ValueError, TypeError):
                            pass
                retry = response.status_code == 429 or response.status_code >= 500
                if retry:
                    if attempt == 2:
                        raise ApiHatasi("HTTP: üç deneme başarısız", response.status_code)
                    delay = 2 ** attempt
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        delay = max(delay, int(retry_after))
                    time.sleep(delay)
                    continue
                if not 200 <= response.status_code < 300:
                    raise ApiHatasi(f"HTTP durum {response.status_code}", response.status_code)
                value = response.json()
                if cached:
                    self.cache.set(key, value)
                return value
            except (requests.RequestException, ValueError):
                if attempt == 2:
                    raise ApiHatasi("HTTP bağlantı/JSON hatası") from None
                time.sleep(2 ** attempt)
        raise ApiHatasi("HTTP başarısız")
