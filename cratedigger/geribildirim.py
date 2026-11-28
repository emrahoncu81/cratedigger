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
