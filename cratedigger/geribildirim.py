import os
import re

from .notyaz import folder
from .puan import normalize


def parse(text):
    for line in text.splitlines():
        if not line.lstrip().startswith('|'):
            continue
        cells = re.split(r'(?<!\\)\|', line.strip())
        if len(cells) < 8:
            continue
        mark = cells[1].strip().lower()
        if mark in {'[x]', '[+]'}:
            name = re.sub(r'\\([\\|\[\]*_`<>])', r'\1', cells[2].strip())
            if name:
                yield normalize(name), mark[1]


def read(root, cache):
    target = folder(root)
    for path in sorted(target.glob('*.md')):
        if path.is_symlink() or not path.is_file():
            continue
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding='utf-8') as stream:
            for name, status in parse(stream.read()):
                cache.remember(name, status)
    return cache.excluded()


def parse_albums(text):
    for line in text.splitlines():
        if not line.lstrip().startswith('|'):
            continue
        cells = re.split(r'(?<!\\)\|', line.strip())
        if len(cells) != 12 or cells[2].strip().lower() not in {'[x]', '[+]'}:
            continue
        match = re.search(r'https://musicbrainz\.org/release-group/([0-9a-f-]{36})\)', cells[10], re.I)
        if match:
            yield match[1].lower(), cells[2].strip()[1].lower()


def read_albums(root, cache):
    # Eski ayrıştırıcı ve kalıcı tablo değişmez; v2 yalnız eski retleri kullanır.
    read(root, cache)
    for path in sorted(folder(root).glob('*.md')):
        if path.is_symlink() or not path.is_file():
            continue
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding='utf-8') as stream:
            for mbid, status in parse_albums(stream.read()):
                cache.album_status(mbid, status)
    return cache.legacy_rejected()
