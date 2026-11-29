import os
import re
from datetime import date
from pathlib import Path

SUBDIR = Path('20_wiki/kisisel/muzik-kesif')
MONTHS = ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
          'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık')
from .puan import OTHER, SECTIONS, STYLE


def folder(root, create=False):
    root = Path(root).resolve()
    current = root
    for part in SUBDIR.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Keşif klasöründe sembolik bağlantı kullanılamaz')
        if create:
            current.mkdir(exist_ok=True)
    if not current.resolve().is_relative_to(root):
        raise ValueError('Obsidian klasör sınırı aşıldı')
    return current


def cell(value):
    value = ' '.join(str(value).split())
    # Dış API metni saf Markdown hücresinde metin olarak gösterilir.
    return re.sub(r'([\\|\[\]*_`<>])', r'\\\1', value)


def frontmatter(today, moc=False):
    return ('---\nkategori: kisisel\n' + ('tur: moc\n' if moc else 'tur: liste\n') +
            f'durum: aktif\nolusturma_tarihi: {today.isoformat()}\n'
            'etiketler: [muzik, kesif, oneri]\n' +
            ('related: "[[kisisel-moc]]"\n' if moc else 'related: "[[muzik-kesif-moc]]"\n') + '---\n\n')


def reason(candidate):
    """En yüksek katkılı en çok 3 arşiv sanatçısı + kaynak kısaltmaları."""
    names = ', '.join(s['name'] for s in candidate.top_seeds(3))
    return names + ' · ' + '+'.join(c for c in ('LB', 'MB', 'DC') if candidate.sources.get(c))


def link(mbid):
    return f'[MB](https://musicbrainz.org/artist/{mbid})'


def render(candidates, summary, today, unmatched=(), discogs=True):
    text = frontmatter(today)
    text += f'# Müzik Keşif — {MONTHS[today.month - 1]} {today.year}: {len(candidates)} yeni sanatçı önerisi\n\n'
    text += '## Özet\n\n' + summary + '\n\n'
    for section in SECTIONS:
        rows = [a for a in candidates if a.section == section]
        if section == OTHER and not rows:
            continue
        text += f'## {section}\n\n'
        if section == STYLE and not discogs:
            text += 'Discogs anahtarı yok.\n\n'
            continue
        if not rows:
            text += 'Bu turda aday yok.\n\n'
            continue
        text += '| İşaret | Sanatçı | Öne çıkan albüm (yıl) | Neden | Puan | Bağlantı |\n'
        text += '| --- | --- | --- | --- | --- | --- |\n'
        for a in rows:
            text += (f'| [ ] | {cell(a.name)} | {cell(a.album)} | {cell(reason(a))} | '
                     f'{a.score:.2f} | {link(a.mbid)} |\n')
        text += '\n'
    text += '## Nasıl işaretlenir\n\n[x] ilgilenmiyorum (bir daha önerilmez), [+] aldım/dinleyeceğim.\n'
    if unmatched:
        text += ('\n## Kimliği bulunamayan arşiv sanatçıları\n\n'
                 + ', '.join(cell(n) for n in unmatched) + '\n')
    return text


def write(root, candidates, summary, today=None, unmatched=(), discogs=True):
    today = today or date.today()
    target = folder(root, create=True)
    moc = target / 'muzik-kesif-moc.md'
    if moc.is_symlink() or (moc.exists() and not moc.is_file()):
        raise ValueError('MOC güvenli bir normal dosya olmalıdır')
    body = render(candidates, summary, today, unmatched, discogs)
    stem = f'{today:%Y-%m}_muzik-kesif_yeni-sanatci-onerileri'
    number = 1
    while True:
        name = stem + (f'-{number}' if number > 1 else '') + '.md'
        path = target / name
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            break
        except FileExistsError:
            number += 1
    with os.fdopen(fd, 'w', encoding='utf-8') as output:
        output.write(body)
    try:
        fd = os.open(moc, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except FileExistsError:
        fd = os.open(moc, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb+') as output:
            output.seek(0, os.SEEK_END)
            size = output.tell()
            if size:
                output.seek(-1, os.SEEK_END)
                if output.read(1) != b'\n':
                    output.write(b'\n')
            output.write(f'- [[{path.stem}]] — {len(candidates)} aday, {today}\n'.encode())
    else:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            output.write(frontmatter(today, moc=True) + '# Müzik Keşif\n\n')
            output.write(f'- [[{path.stem}]] — {len(candidates)} aday, {today}\n')
    return path


ALBUM_HEADER = '| # | İşaret | Albüm | Sanatçı | Yıl | Stil | Puan | Oy | Neden | Bağlantı |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n'


def render_albums(canon, personal, summary, today, local, decades, unmatched=()):
    kind = 'yerli' if local else 'yabanci'
    label = 'yerli' if local else 'yabancı'
    text = frontmatter(today).replace('[muzik, kesif, oneri]', f'[muzik, kesif, album, {kind}]')
    text += f'# Müzik Keşif — {MONTHS[today.month-1]} {today.year}: {len(canon)+len(personal)} {label} albüm\n\n'
    text += '## Özet\n\n' + summary + '\n\n## Kanon\n\n'
    number = 0

    def table(rows, personal_section=False):
        nonlocal number
        if not rows:
            return 'Eşik ve eleme sonrası uygun albüm yok.\n\n'
        body = ALBUM_HEADER
        for a in rows:
            number += 1
            why = a.reason if personal_section else f'Discogs ort. {a.average:.2f} ({a.votes} oy)'
            if not personal_section and a.owned_artist:
                why += '; arşivde sanatçı var'
            body += (f'| {number} | [ ] | {cell(a.title)} | {cell(a.artist)} | {a.year} | '
                f'{cell(", ".join(a.styles[:2]))} | {a.score:.2f} | {a.votes} | {cell(why)} | '
                f'[DC](https://www.discogs.com/master/{a.master}) '
                f'[MB](https://musicbrainz.org/release-group/{a.mbid}) |\n')
        return body + '\n'

    for d in decades:
        suffix = "lar" if d % 100 in {10, 60, 90} else "ler"
        text += f"### {d}'{suffix}\n\n" + table([a for a in canon if a.decade == d])
    text += '## Senin için\n\n' + table(personal, True)
    text += ('## Nasıl işaretlenir\n\n[x] kalıcı ret; [+] kalıcı alındı. '
             'İşaretsiz albümler ayarlanan bekletme süresince tekrar gösterilmez.\n')
    if not local:
        text += '\n## Kimliği bulunamayan arşiv sanatçıları\n\n' + (', '.join(cell(n) for n in unmatched) or 'Yok.') + '\n'
    return text


def write_albums(root, canon, personal, summary, local, decades, today=None, unmatched=(), cache=None):
    today = today or date.today()
    target = folder(root, create=True)
    moc = target / 'muzik-kesif-moc.md'
    if moc.is_symlink() or (moc.exists() and not moc.is_file()):
        raise ValueError('MOC güvenli bir normal dosya olmalıdır')
    body = render_albums(canon, personal, summary, today, local, decades, unmatched)
    kind = 'yerli' if local else 'yabanci'
    stem = f'{today:%Y-%m}_muzik-kesif_{kind}-albumler'
    number = 1
    while True:
        path = target / (stem + (f'-{number}' if number > 1 else '') + '.md')
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            break
        except FileExistsError:
            number += 1
    with os.fdopen(fd, 'w', encoding='utf-8') as output:
        output.write(body)
        output.flush()
        os.fsync(output.fileno())
    # Not yazıldıktan hemen sonra: MOC hatasında bile gösterimler kaybolmaz.
    if cache is not None:
        cache.shown([a.mbid for a in canon + personal], today)
    try:
        fd = os.open(moc, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except FileExistsError:
        fd = os.open(moc, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb+') as output:
            output.seek(0, os.SEEK_END)
            if output.tell():
                output.seek(-1, os.SEEK_END)
                if output.read(1) != b'\n':
                    output.write(b'\n')
            output.write(f'- [[{path.stem}]] — {len(canon)+len(personal)} albüm, {today}\n'.encode())
    else:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            output.write(frontmatter(today, moc=True) + '# Müzik Keşif\n\n')
            output.write(f'- [[{path.stem}]] — {len(canon)+len(personal)} albüm, {today}\n')
    return path
