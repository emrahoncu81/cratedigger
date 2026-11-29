import hashlib
import math
import logging
import json
from datetime import date
from urllib.parse import urlsplit

import pytest
import requests

from cratedigger.__main__ import ALGORITHM, discover, run
from cratedigger.geribildirim import parse, read
from cratedigger.http import ApiHatasi, Http
from cratedigger.kaynaklar.discogs import Discogs
from cratedigger.kaynaklar.listenbrainz import ListenBrainz
from cratedigger.kaynaklar.musicbrainz import MusicBrainz
from cratedigger.navidrome import Navidrome
from cratedigger.notyaz import SUBDIR, folder, render, write
from cratedigger.onbellek import Onbellek
from cratedigger.puan import Aday, normalize, rank, select
from cratedigger.kaynaklar import populerlik

SEED = '11111111-1111-4111-8111-111111111111'
NEW = '22222222-2222-4222-8222-222222222222'
OTHER = '33333333-3333-4333-8333-333333333333'


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Gerçek HTTP çağrısı yasak')
    monkeypatch.setattr(requests.sessions.Session, 'request', forbidden)
    monkeypatch.setattr('cratedigger.http.time.sleep', lambda _: None)


@pytest.fixture
def cache(tmp_path):
    value = Onbellek(tmp_path / 'cache.sqlite')
    yield value
    value.close()


class FakeSession:
    def __init__(self, route):
        self.route = route
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        status, value = self.route(url, kwargs['params'])
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(value).encode()
        return response

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        status, value = self.route(url, kwargs['json'])
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(value).encode()
        return response


def test_normalize_and_owned_filter():
    assert normalize('  The BÖHREN  ') == 'bohren'
    assert normalize('İSİM Işık') == 'isim isik'
    a = Aday('Bohren', NEW)
    b = Aday('Başka yazım', SEED)
    c = Aday('Kalan', OTHER)
    # İsim eşleşmesi ve MBID eşleşmesi ayrı kapılardır.
    ordered, removed = rank([a, b, c], [{'name': 'The BÖHREN', 'mbid': SEED}], set())
    assert ordered == [c] and removed == 2


def test_feedback_parse_and_permanence(tmp_path, cache):
    a = Aday('The BÖHREN | Trio', NEW)
    b = Aday('Alındı', OTHER)
    body = render([a, b], 'özet', date(2026, 11, 1))
    body = body.replace('| [ ] | The', '| [x] | The').replace('| [ ] | Alındı', '| [+] | Alındı')
    assert set(parse(body)) == {('bohren | trio', 'x'), ('alındı'.replace('ı', 'i'), '+')}
    target = folder(tmp_path, create=True)
    note = target / '2026-11_muzik-kesif_yeni-sanatci-onerileri.md'
    note.write_text(body)
    assert read(tmp_path, cache) == {'bohren | trio', 'alindi'}
    note.unlink()
    cache.remember('bohren | trio', '+')
    assert cache.db.execute("SELECT status FROM feedback WHERE name='bohren | trio'").fetchone()[0] == 'x'
    assert read(tmp_path, cache) == {'bohren | trio', 'alindi'}


def test_score_ranking_and_duplicate_weight():
    a, b = Aday('A', NEW), Aday('B', OTHER)
    seed = {'name': 'Seed', 'albums': 9}
    a.add(seed, 'LB')
    a.add(seed, 'MB')
    b.add(seed, 'LB')
    w = min(2, 1 + math.log2(10) / 4)
    assert a.score == pytest.approx(w + 4)
    assert rank([b, a], [], set())[0] == [a, b]
    select([a, b])
    assert a.section == 'Güçlü adaylar'
    assert rank([a], [], {'a'}) == ([], 1)


def test_note_collision_and_moc_append(tmp_path):
    today = date(2026, 11, 28)
    first = write(tmp_path, [], 'ilk', today)
    original = first.read_bytes()
    moc = first.parent / 'muzik-kesif-moc.md'
    original_moc = moc.read_bytes()
    second = write(tmp_path, [], 'ikinci', today)
    assert second.name == '2026-11_muzik-kesif_yeni-sanatci-onerileri-2.md'
    assert first.read_bytes() == original
    assert moc.read_bytes().startswith(original_moc)
    assert f'- [[{second.stem}]] — 0 aday, 2026-11-28' in moc.read_text()
    assert 'Kasım 2026' in second.read_text()


def test_writer_rejects_folder_escape(tmp_path):
    root, outside = tmp_path / 'vault', tmp_path / 'outside'
    root.mkdir()
    outside.mkdir()
    (root / '20_wiki').symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        write(root, [], 'test')
    assert list(outside.iterdir()) == []


def test_writer_rejects_moc_symlink_and_does_not_overwrite_note_symlink(tmp_path):
    (tmp_path / 'vault').mkdir()  # Docker'ın mevcut volume kökü.
    target = folder(tmp_path / 'vault', create=True)
    outside = tmp_path / 'outside.md'
    outside.write_text('dokunma')
    moc = target / 'muzik-kesif-moc.md'
    moc.symlink_to(outside)
    with pytest.raises(ValueError):
        write(tmp_path / 'vault', [], 'test')
    moc.unlink()
    (target / '2026-11_muzik-kesif_yeni-sanatci-onerileri.md').symlink_to(outside)
    path = write(tmp_path / 'vault', [], 'test', date(2026, 11, 28))
    assert path.stem.endswith('-2')
    assert outside.read_text() == 'dokunma'


def test_http_retry_three_attempts_and_cache(cache):
    session = FakeSession(lambda u, p: (503, {}))
    http = Http(cache, 'test@example.com', session)
    with pytest.raises(ApiHatasi):
        http.get('https://musicbrainz.org/ws/2/artist')
    assert len(session.calls) == 3
    session.route = lambda u, p: (200, {'ok': True})
    assert http.get('https://musicbrainz.org/ws/2/artist') == {'ok': True}
    http.get('https://musicbrainz.org/ws/2/artist')
    assert len(session.calls) == 4
    assert session.calls[-1][1]['headers']['User-Agent'] == 'cratedigger/0.1 ( test@example.com )'


def test_http_429_then_success(cache):
    session = FakeSession(lambda u, p: (429, {}) if len(session.calls) < 3 else (200, []))
    assert Http(cache, 'test@example.com', session).get('https://api.discogs.com/test') == []
    assert len(session.calls) == 3


def test_rate_limit_wait(cache, monkeypatch):
    waits = []
    monkeypatch.setattr('cratedigger.http.time.monotonic', lambda: 100.0)
    monkeypatch.setattr('cratedigger.http.time.sleep', waits.append)
    session = FakeSession(lambda u, p: (200, {}))
    http = Http(cache, 'test@example.com', session)
    for host in ('musicbrainz.org', 'api.discogs.com'):
        http.get(f'https://{host}/first')
        http.get(f'https://{host}/second')
    assert waits == [0, 1, 0, 1]


def test_cache_expiration(cache):
    cache.set('x', [])
    assert cache.get('x') == (True, [])
    cache.db.execute('UPDATE cache SET timestamp=timestamp-91*86400')
    assert cache.get('x') == (False, None)


def test_mb_identity_threshold_and_album_pagination(cache):
    def route(url, params):
        if url.endswith('/artist'):
            return 200, {'artists': [{'id': NEW, 'name': 'Low', 'score': 89},
                                     {'id': OTHER, 'name': 'Best', 'score': 95}]}
        live = {'id': 'g1', 'title': 'Live', 'primary-type': 'Album', 'secondary-types': ['Live'], 'first-release-date': '1960'}
        later = {'id': 'g2', 'title': 'Later', 'primary-type': 'Album', 'secondary-types': [], 'first-release-date': '2000'}
        first = {'id': 'g3', 'title': 'First', 'primary-type': 'Album', 'secondary-types': [], 'first-release-date': '1990-03'}
        if params['offset'] == 0:
            return 200, {'release-count': 3, 'releases': [
                {'status': 'Official', 'release-group': live},
                {'status': 'Official', 'release-group': first}]}
        return 200, {'release-count': 3, 'releases': [
            {'status': 'Official', 'release-group': later}]}
    session = FakeSession(route)
    mb = MusicBrainz(Http(cache, 'test@example.com', session))
    assert mb.resolve('Name')['mbid'] == OTHER
    session.route = lambda u, p: (200, {'artists': [{'id': NEW, 'name': 'Low', 'score': 89}]})
    assert mb.resolve('Other name') is None
    session.route = route
    assert mb.album(NEW) == 'First (1990)'


def test_listenbrainz_and_mb_relationships(cache):
    def route(url, params):
        if 'listenbrainz' in url:
            assert params == {'artist_mbids': SEED, 'algorithm': ALGORITHM}
            return 200, [{'artist_mbid': NEW, 'name': 'Yeni', 'score': 123}]
        return 200, {'relations': [
            {'type': 'member of band', 'artist': {'name': 'Yeni', 'id': NEW}},
            {'type': 'instrument', 'artist': {'name': 'Hayır', 'id': OTHER}}]}
    http = Http(cache, 'test@example.com', FakeSession(route))
    seed = {'name': 'Seed', 'mbid': SEED, 'albums': 3}
    assert ListenBrainz(http, ALGORITHM).candidates(seed) == [{'name': 'Yeni', 'mbid': NEW}]
    assert MusicBrainz(http).candidates(seed) == [{'name': 'Yeni', 'mbid': NEW}]


def test_navidrome_token_and_fresh_inventory(cache):
    def route(url, params):
        assert params['t'] == hashlib.md5(('secret' + params['s']).encode()).hexdigest()
        assert params['v'] == '1.16.1' and params['c'] == 'cratedigger' and 'p' not in params
        if 'getArtists' in url:
            data = {'artists': {'index': [{'artist': [{'id': '1', 'name': 'Seed', 'albumCount': 4}]}]}}
        elif 'getArtist.' in url:
            data = {'artist': {'musicBrainzId': SEED, 'albumCount': 2}}
        else:
            data = {'albumList2': {'album': [{'id': 'a'}, {'id': 'b'}]}}
        return 200, {'subsonic-response': {'status': 'ok', **data}}
    session = FakeSession(route)
    nav = Navidrome(Http(cache, 'test@example.com', session), 'https://nav.local', 'user', 'secret')
    assert nav.library() == ([{'name': 'Seed', 'mbid': SEED, 'albums': 4}], 2)
    nav.library()
    assert sum('getArtist.' in u for u, _ in session.calls) == 1
    assert 'secret' not in repr(cache.db.execute('SELECT * FROM cache').fetchall())


def test_discogs_style_label_intersection(cache):
    def route(url, params):
        if url.endswith('/database/search') and 'artist' in params:
            return 200, {'results': [{'style': ['Ambient'], 'label': ['ECM']}]}
        if url.endswith('/database/search'):
            assert params['style'] == 'Ambient' and params['label'] == 'ECM'
            return 200, {'results': [{'id': 42, 'community': {'have': 100}}]}
        if '/releases/' in url:
            return 200, {'artists': [{'name': 'Yeni (2)'}]}
        return 200, {'artists': [{'id': NEW, 'name': 'Yeni', 'score': 100}]}
    session = FakeSession(route)
    http = Http(cache, 'test@example.com', session)
    assert Discogs(http, 'private-token', MusicBrainz(http)).candidates(
        {'name': 'Seed', 'mbid': SEED}) == [{'name': 'Yeni', 'mbid': NEW}]
    assert session.calls[0][1]['headers']['Authorization'] == 'Discogs token=private-token'
    assert 'private-token' not in repr(cache.db.execute('SELECT * FROM cache').fetchall())


def test_source_failure_run_continues_dry_then_writes(tmp_path, cache, capsys, caplog):
    def route(url, params):
        if 'getArtists' in url:
            value = {'artists': {'index': [{'artist': [{'id': '1', 'name': 'Seed', 'musicBrainzId': SEED, 'albumCount': 3}]}]}}
        elif 'getArtist.' in url:
            value = {'artist': {'musicBrainzId': SEED}}
        elif 'getAlbumList2' in url:
            value = {'albumList2': {'album': [{'id': 'a'}]}}
        elif 'listenbrainz' in url:
            return 503, {'error': 'private-secret'}
        elif '/release-group' in url:
            return 200, {'release-groups': []}
        else:
            return 200, {'relations': [{'type': 'collaboration', 'artist': {'id': NEW, 'name': 'Yeni'}}]}
        return 200, {'subsonic-response': {'status': 'ok', **value}}
    (tmp_path / 'vault').mkdir()  # Docker'ın mevcut volume kökü.
    env = {'NAVIDROME_URL': 'https://nav.local', 'NAVIDROME_USER': 'user',
           'NAVIDROME_PASS': 'private-secret', 'OBSIDIAN_DIR': str(tmp_path / 'vault')}
    http = Http(cache, 'test@example.com', FakeSession(route))
    selected = run(http, cache, env, dry=True)
    assert [a.name for a in selected] == ['Yeni']
    assert list((tmp_path / 'vault').iterdir()) == []
    assert 'Kuru tur' in capsys.readouterr().out
    run(http, cache, env)
    notes = list((tmp_path / 'vault' / SUBDIR).glob('*onerileri.md'))
    assert len(notes) == 1 and 'Yeni' in notes[0].read_text()
    assert 'private-secret' not in caplog.text


def test_unmatched_seed_does_not_generate_candidates(cache):
    session = FakeSession(lambda u, p: (200, {'artists': [{'id': SEED, 'name': 'Low', 'score': 89}]}))
    mb = MusicBrainz(Http(cache, 'test@example.com', session))
    result, used, unmatched, errors = discover([{'name': 'Unknown', 'albums': 2}], [mb], mb, cache)
    assert result == [] and used == set() and unmatched == 1 and errors == 0
    assert len(session.calls) == 1


def test_top_fifty_and_second_round_uses_source_cache(tmp_path, cache):
    from uuid import UUID
    rows = [{'artist_mbid': str(UUID(int=i + 100)), 'name': f'Yeni {i:02d}'} for i in range(65)]
    seeds = [{'id': str(n), 'name': f'Seed {n}', 'musicBrainzId': str(UUID(int=n + 1)), 'albumCount': 2}
             for n in range(7)]
    def route(url, params):
        if '/popularity/' in url:
            return 200, [{'artist_mbid': m, 'total_listen_count': None, 'total_user_count': None}
                         for m in params['artist_mbids']]
        if 'getArtists' in url:
            value = {'artists': {'index': [{'artist': seeds}]}}
        elif 'getArtist.' in url:
            value = {'artist': {}}
        elif 'getAlbumList2' in url:
            value = {'albumList2': {}}
        elif 'listenbrainz' in url:
            n = int(UUID(params['artist_mbids'])) - 1
            return 200, rows[n * 10:(n + 1) * 10]
        elif '/release-group' in url:
            return 200, {'release-groups': []}
        else:
            return 200, {'relations': []}
        return 200, {'subsonic-response': {'status': 'ok', **value}}
    session = FakeSession(route)
    http = Http(cache, 'test@example.com', session)
    env = {'NAVIDROME_URL': 'https://nav.local', 'NAVIDROME_USER': 'u',
           'NAVIDROME_PASS': 'p', 'OBSIDIAN_DIR': str(tmp_path / 'vault')}
    first = run(http, cache, env, dry=True)
    before = sum('nav.local' not in url for url, _ in session.calls)
    second = run(http, cache, env, dry=True)
    after = sum('nav.local' not in url for url, _ in session.calls)
    assert len(first) == len(second) == 50
    assert first[0].name == 'Yeni 00' and first[-1].name == 'Yeni 49'
    assert before == after


# --- Puan turu: madde 1–10 ---

def seed(name, albums=1, mbid=SEED):
    return {'name': name, 'albums': albums, 'mbid': mbid}


def test_popular_candidate_penalty():
    quiet, famous = Aday('Sessiz', NEW), Aday('Ünlü', OTHER)
    for a in (quiet, famous):
        a.add(seed('S1'), 'LB', 0.8)
    quiet.users, famous.users = 50, 400_000
    assert quiet.raw_score == famous.raw_score
    assert famous.score == pytest.approx(famous.raw_score / (1 + math.log10(401)))
    assert rank([famous, quiet], [], set())[0] == [quiet, famous]


def test_popularity_fetch_batches_and_cache(cache):
    from uuid import UUID
    mbids = [str(UUID(int=i + 1000)) for i in range(150)]
    def route(url, body):
        assert url == 'https://api.listenbrainz.org/1/popularity/artist'
        assert len(body['artist_mbids']) <= 100
        return 200, [{'artist_mbid': m, 'total_listen_count': 5, 'total_user_count': 7 if m != mbids[0] else None}
                     for m in body['artist_mbids']]
    session = FakeSession(route)
    http = Http(cache, 'test@example.com', session)
    counts = populerlik.fetch(http, cache, mbids)
    assert counts[mbids[0]] == 0 and counts[mbids[1]] == 7 and len(session.calls) == 2
    assert populerlik.fetch(http, cache, mbids) == counts and len(session.calls) == 2


def test_listenbrainz_top_ten_normalized(cache):
    from uuid import UUID
    rows = [{'artist_mbid': str(UUID(int=i + 500)), 'name': f'A{i:02d}', 'score': 100 - i} for i in range(15)]
    rows.append({'artist_mbid': SEED, 'name': 'Kendisi', 'score': 1000})
    http = Http(cache, 'test@example.com', FakeSession(lambda u, p: (200, rows)))
    result = ListenBrainz(http, ALGORITHM).scored(seed('Seed'))
    assert [r['name'] for r in result] == [f'A{i:02d}' for i in range(10)]
    assert result[0]['score'] == 1.0 and result[-1]['score'] == pytest.approx(91 / 100)


def test_album_weight_cap():
    from cratedigger.puan import weight
    assert weight({'albums': 0}) == 1.0
    assert weight({'albums': 15}) == pytest.approx(2.0)
    assert weight({'albums': 400}) == 2.0
    big, small = Aday('Büyük', NEW), Aday('Küçük', OTHER)
    big.add(seed('Arşiv', 500), 'LB', 1.0)
    small.add(seed('Arşiv', 15), 'LB', 1.0)
    assert big.score == pytest.approx(small.score) == pytest.approx(4.0)


def test_release_group_selection(cache):
    def rg(i, title, secondary=(), date='2000'):
        return {'id': i, 'title': title, 'primary-type': 'Album', 'secondary-types': list(secondary),
                'first-release-date': date}
    comp, demo, live = rg('c', 'Hits', ['Compilation']), rg('d', 'Demos', ['Demo']), rg('l', 'Live', ['Live'])
    rare, popular, tied = rg('r', 'Infinite', date='1996'), rg('p', 'Ana Albüm', date='2000-05'), rg('t', 'Eş', date='2003')
    releases = [{'status': 'Official', 'release-group': g} for g in (comp, comp, comp, comp, demo, demo, demo, live, live, live, live)]
    releases += [{'status': 'Official', 'release-group': rare}]
    releases += [{'status': 'Official', 'release-group': popular}] * 3 + [{'status': 'Official', 'release-group': tied}] * 3
    releases += [{'status': 'Promotion', 'release-group': rg('s', 'Sampler')}] * 9
    def route(url, params):
        assert url.endswith('/release') and params['status'] == 'official' and params['inc'] == 'release-groups'
        return 200, {'release-count': len(releases), 'releases': releases}
    mb = MusicBrainz(Http(cache, 'test@example.com', FakeSession(route)))
    assert mb.album(NEW) == 'Ana Albüm (2000)'
    mb.http.session.route = lambda u, p: (200, {'release-count': 1, 'releases': [{'status': 'Official', 'release-group': comp}]})
    assert mb.album(OTHER) == '—'


def test_mb_relationship_candidates_both_directions(cache):
    def route(url, params):
        assert params['inc'] == 'artist-rels'
        return 200, {'relations': [
            {'type': 'member of band', 'direction': 'backward', 'target-type': 'artist', 'artist': {'name': 'Üye', 'id': NEW}},
            {'type': 'member of band', 'direction': 'forward', 'target-type': 'artist', 'artist': {'name': 'Grup', 'id': OTHER}},
            {'type': 'collaboration', 'direction': 'forward', 'target-type': 'artist',
             'artist': {'name': 'Ortak', 'id': '44444444-4444-4444-8444-444444444444'}},
            {'type': 'is person', 'target-type': 'artist', 'artist': {'name': 'Gerçek Ad', 'id': '55555555-5555-4555-8555-555555555555'}},
            {'type': 'supporting musician', 'target-type': 'artist', 'artist': {'name': 'Destek', 'id': '66666666-6666-4666-8666-666666666666'}}]}
    http = Http(cache, 'test@example.com', FakeSession(route))
    mb = MusicBrainz(http)
    found, *_ = discover([seed('Seed', 3)], [mb], mb, cache)
    assert sorted(a.name for a in found) == ['Grup', 'Ortak', 'Üye']
    picked = select(found, discogs=False)
    assert all(a.section == 'Yan projeler ve ilişkiler' for a in picked)
    assert 'MB' in render(picked, 'özet', date(2026, 11, 29))


def test_popularity_failure_run_continues(tmp_path, cache, caplog):
    def route(url, params):
        if '/popularity/' in url:
            return 500, {'error': 'x'}
        if 'getArtists' in url:
            value = {'artists': {'index': [{'artist': [
                {'id': '1', 'name': 'Seed', 'musicBrainzId': SEED, 'albumCount': 3},
                {'id': '2', 'name': 'Etiketsiz', 'albumCount': 1}]}]}}
        elif 'getArtist.' in url:
            value = {'artist': {}}
        elif 'getAlbumList2' in url:
            value = {'albumList2': {'album': [{'id': 'a'}]}}
        elif 'listenbrainz' in url:
            return 200, [{'artist_mbid': NEW, 'name': 'Yeni', 'score': 5}]
        elif url.endswith('/artist'):
            return 200, {'artists': []}
        else:
            return 200, {'relations': []}
        return 200, {'subsonic-response': {'status': 'ok', **value}}
    (tmp_path / 'vault').mkdir()
    env = {'NAVIDROME_URL': 'https://nav.local', 'NAVIDROME_USER': 'u',
           'NAVIDROME_PASS': 'p', 'OBSIDIAN_DIR': str(tmp_path / 'vault')}
    caplog.set_level(logging.INFO, logger='cratedigger')
    selected = run(Http(cache, 'test@example.com', FakeSession(route)), cache, env)
    assert [a.name for a in selected] == ['Yeni'] and selected[0].users is None
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and 'popülerlik' in r.getMessage()]
    assert len(warnings) == 1 and 'HTTP 500' in warnings[0].getMessage()
    text = next((tmp_path / 'vault' / SUBDIR).glob('*onerileri.md')).read_text()
    assert text.rstrip().endswith('## Kimliği bulunamayan arşiv sanatçıları\n\nEtiketsiz')
    assert 'Discogs anahtarı yok' in text


def test_link_reason_and_unmatched_section():
    a = Aday('Yeni', NEW)
    a.add(seed('Az', 1), 'LB', 0.2)
    a.add(seed('Çok', 1), 'LB', 1.0)
    a.add(seed('Orta', 1), 'MB', 0.6)
    a.add(seed('Dördüncü', 1), 'LB', 0.1)
    select([a])
    body = render([a], 'özet', date(2026, 11, 29))
    row = next(line for line in body.splitlines() if line.startswith('| [ ] | Yeni'))
    assert row.endswith(f'| [MB](https://musicbrainz.org/artist/{NEW}) |')
    assert '| Çok, Orta, Az · LB+MB |' in row
    assert list(parse(body.replace('| [ ] | Yeni', '| [x] | Yeni'))) == [('yeni', 'x')]
    assert 'Kimliği bulunamayan' not in body
    body = render([a], 'özet', date(2026, 11, 29), unmatched=['Bir', 'İki|Üç'])
    assert body.endswith('## Kimliği bulunamayan arşiv sanatçıları\n\nBir, İki\\|Üç\n')


def test_sections_unique_and_limits():
    from uuid import UUID
    pool = []
    for i in range(60):
        a = Aday(f'Aday {i:02d}', str(UUID(int=i + 9000)))
        for n in range(3 if i < 25 else 1):
            a.add(seed(f'S{n}', 1), 'LB', 1.0)
        pool.append(a)
    for a in pool[40:55]:
        a.contrib.clear()
        a.seeds.clear()
        a.sources.clear()
        a.add(seed('Grup', 1), 'MB', 1.0)
    picked = select(pool, discogs=False)
    sections = [a.section for a in picked]
    assert sections.count('Güçlü adaylar') == 20
    assert sections.count('Yan projeler ve ilişkiler') == 10
    assert len(picked) == 50 and len({id(a) for a in picked}) == 50
