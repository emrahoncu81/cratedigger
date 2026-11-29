import json
import math
import os
import re
import subprocess
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

import pytest

from cratedigger import album, ayarlar, geribildirim, notyaz
from cratedigger.__main__ import run, ALGORITHM
from cratedigger.kaynaklar import kanon
from cratedigger.kaynaklar.discogs import Discogs
from cratedigger.kaynaklar.musicbrainz import MusicBrainz
from cratedigger.puan import Aday, normalize
from cratedigger.tur import acquire
from test_cratedigger import cache, no_network, FakeSession, Http, SEED, NEW, OTHER

TODAY = date(2026, 11, 29)


def record(i=1, **kwargs):
    defaults = dict(mbid=f'{i:08d}-1111-4111-8111-111111111111', title=f'Album {i}',
        artist=f'Artist {i}', artist_id=f'artist-{i}', year=1970, master=42,
        average=4.5, votes=100, styles=['Rock', 'Folk', 'Other'])
    return album.Album(**(defaults | kwargs))


def config(**kwargs):
    return ayarlar.read({}) | kwargs


def pick(rows, **kwargs):
    params = dict(cfg=config(YABANCI_KANON=1, YABANCI_SENIN=1), local=False,
                  owned=[], rejected=set(), blocked=set(), inventory=[], today=TODAY)
    return album.select(rows, **(params | kwargs))


def test_quality_bonus_and_gates():
    assert album.quality(4.5, 100, 20) == pytest.approx((450+76)/120)
    assert album.quality(4.5, 100, 20, have=99) == pytest.approx((450+76)/120+.1)
    assert album.quality(4.5, 100, 20, have=10**10, want=30) == pytest.approx((450+76)/120+.25)
    rows = [record(1, average=3), record(2, votes=19, average=5), record(3)]
    canon, _, stats, _, _ = pick(rows)
    assert [a.mbid for a in canon] == [rows[2].mbid]
    assert stats['esik'] == 2
    assert not pick([record(average=3.89)], cfg=config(YABANCI_ESIK=3.9), prior=3.89)[0]


@pytest.mark.parametrize('artist,release,expected', [
    ({'country':'TR'}, {}, True), ({'area':{'iso-3166-1-codes':['TR']}}, {}, True),
    ({'area':{'name':'Türkiye'}}, {}, True), ({'country':'US'}, {'country':'Turkey'}, True),
    ({}, {}, False), ({'country':'GB'}, {'country':'UK'}, False)])
def test_domestic(artist, release, expected):
    assert album.domestic(artist, release) == expected


def test_equal_decade_shares_and_transfer():
    decades = [1960, 1970, 1980]
    rows = [record(i, year=d, score=5-i/100) for i, d in enumerate([1960]*5+[1970]*5+[1980]*5, 1)]
    selected, initial, missing = album.distribute(rows, 8, decades)
    assert [sum(a.decade == d for a in selected) for d in decades] == [3, 3, 2]
    assert sum(initial.values()) == sum(missing.values()) == 0
    # 1970'in boş payı eşit uzaklıktaki sonraki 1980'e gider.
    rows = [record(1, year=1960), record(2, year=1980), record(3, year=1980)]
    selected, initial, missing = album.distribute(rows, 3, decades)
    assert [a.year for a in selected] == [1960, 1980, 1980]
    assert initial == {1960:0, 1970:1, 1980:0} and sum(missing.values()) == 0
    selected, _, missing = album.distribute(rows[:1], 3, decades)
    assert len(selected) == 1 and missing == {1960:0, 1970:1, 1980:1}


def test_cap_keeps_best_five_across_sections():
    rows = [record(i, artist_id='same', average=5-i/100, personal=1, year=1960+(i%7)*10) for i in range(1, 10)]
    canon, personal, *_ = pick(rows, cfg=config(YABANCI_KANON=2, YABANCI_SENIN=10))
    assert {a.mbid for a in canon+personal} == {a.mbid for a in rows[:5]}
    assert len(canon+personal) == 5


@pytest.mark.parametrize('inventory', [
    [{'musicBrainzReleaseGroupId':'00000001-1111-4111-8111-111111111111'}],
    [{'musicBrainzId':'release-id'}], [{'artist':'THE Artist 1', 'name':'Album 1'}]])
def test_owned_by_mbid_or_name(inventory):
    a = record(releases=['release-id'])
    assert album.owned_album(a, inventory)
    assert pick([a], inventory=inventory)[2]['sahip'] == 1
    assert not album.owned_album(a, [{'musicBrainzId':'different', 'artist':a.artist, 'name':a.title}])


def test_canon_personal_no_repeat_and_owned_artist_rules():
    rows = [record(1, personal=1), record(2, personal=.5), record(3, personal=1)]
    canon, personal, *_ = pick(rows, owned=[{'name':rows[2].artist}])
    assert len(canon) == len(personal) == 1
    assert {a.mbid for a in canon}.isdisjoint(a.mbid for a in personal)
    assert rows[2] not in personal
    # Kanonda arşiv sanatçısı olabilir.
    assert pick([rows[2]], owned=[{'name':rows[2].artist}])[0] == [rows[2]]


def test_calendar_hold_permanent_feedback_and_legacy(tmp_path, cache):
    cache.shown([NEW], date(2026, 8, 29))
    assert NEW not in cache.blocked_albums(TODAY, 3)
    cache.shown([NEW], date(2026, 8, 30))
    assert NEW in cache.blocked_albums(TODAY, 3)
    assert NEW not in cache.blocked_albums(TODAY, 0)
    cache.shown([OTHER], date(2024, 1, 31))
    assert OTHER not in cache.blocked_albums(date(2024, 4, 30), 3)
    path = notyaz.folder(tmp_path, create=True)
    old = '| [x] | Rejected | — | reason | 1 | link |\n| [+] | Acquired | — | reason | 1 | link |\n'
    (path/'legacy.md').write_text(old)
    a = record(mbid=NEW)
    text = notyaz.render_albums([a], [], 'özet', TODAY, False, [1970])
    text = text.replace('| 1 | [ ] |', '| 1 | [+] |')
    (path/'new.md').write_text(text)
    assert geribildirim.read_albums(tmp_path, cache) == {'rejected'}
    assert (path/'legacy.md').read_text() == old
    assert NEW in cache.blocked_albums(date(2035,1,1), 0)
    cache.album_status(NEW, 'x')
    cache.album_status(NEW, '+')
    assert cache.db.execute('SELECT status FROM album_feedback WHERE mbid=?',(NEW,)).fetchone() == ('x',)
    assert cache.db.execute('SELECT first_seen,last_seen FROM album_shown WHERE mbid=?',(NEW,)).fetchone() == ('2026-08-29','2026-08-30')


def test_discogs_match_priority_fallback_ambiguity(cache):
    calls=[]
    rows=[{'id':42, 'title':'Artist - Álbum', 'year':1971}]
    def route(url, p):
        calls.append(p)
        assert p['type']=='master' and p['artist']=='Artist'
        return 200, {'results':rows}
    dc=Discogs(Http(cache,'test@example.com',FakeSession(route)),'fake',None)
    group={'title':'Album','first-release-date':'1970', 'relations':[{'url':{'resource':'https://www.discogs.com/master/99-title'}}]}
    assert dc.match(group,'Artist') == 99 and not calls
    group['relations']=[]
    assert dc.match(group,'Artist') == 42
    rows.append({'id':43,'title':'Artist - Album','year':1969})
    group['title']='Album '
    assert dc.match(group,'Artist') is None
    rows[:]=[{'id':44,'title':'Artist - Different','year':1970}]
    group['title']='Album  '
    assert dc.match(group,'Artist') is None


def test_discogs_main_release_rating(cache):
    def route(url,p):
        if '/masters/' in url: return 200, {'main_release':123}
        assert url.endswith('/releases/123')
        return 200, {'community':{'rating':{'average':4.4,'count':80},'have':99,'want':1}}
    dc=Discogs(Http(cache,'test@example.com',FakeSession(route)),'fake',None)
    group={'relations':[{'url':{'resource':'https://discogs.com/master/42'}}]}
    master, release=dc.album(group,'Artist')
    assert master == 42 and release['community']['rating'] == {'average':4.4,'count':80}


def test_two_note_names_tables_numbering_and_preservation(tmp_path, cache):
    a,b=record(1, mbid=NEW, owned_artist=True),record(2,mbid=OTHER,reason='Seed')
    paths=[notyaz.write_albums(tmp_path,[a],[b],'Özet',local,[1960,1970],TODAY,['Unknown'],cache) for local in (False,True)]
    original=paths[0].read_bytes()
    moc=(paths[0].parent/'muzik-kesif-moc.md').read_bytes()
    again=notyaz.write_albums(tmp_path,[a],[b],'Özet',False,[1970],TODAY)
    assert [p.name for p in paths]==['2026-11_muzik-kesif_yabanci-albumler.md','2026-11_muzik-kesif_yerli-albumler.md']
    assert again.name=='2026-11_muzik-kesif_yabanci-albumler-2.md'
    assert paths[0].read_bytes()==original
    assert (paths[0].parent/'muzik-kesif-moc.md').read_bytes().startswith(moc)
    body=paths[0].read_text()
    assert re.findall(r'^\| (\d+) \|',body,re.M)==['1','2']
    assert '| # | İşaret | Albüm | Sanatçı | Yıl | Stil | Puan | Oy | Neden | Bağlantı |' in body
    assert '[DC](https://www.discogs.com/master/42) [MB](https://musicbrainz.org/release-group/'+NEW+')' in body
    assert 'arşivde sanatçı var' in body and '| Rock, Folk |' in body
    assert "### 1960'lar" in body and '## Senin için' in body
    assert 'etiketler: [muzik, kesif, album, yabanci]' in body
    assert 'Kimliği bulunamayan' not in paths[1].read_text()
    assert NEW in cache.blocked_albums(TODAY,3)


def test_album_writer_folder_and_symlink_boundaries(tmp_path):
    vault=tmp_path/'vault';vault.mkdir()
    outside=tmp_path/'outside';outside.mkdir()
    (vault/'20_wiki').symlink_to(outside)
    with pytest.raises(ValueError): notyaz.write_albums(vault,[],[],'',False,[1960])
    (vault/'20_wiki').unlink()
    target=notyaz.folder(vault,create=True)
    untouched=outside/'note.md';untouched.write_text('unchanged')
    moc=target/'muzik-kesif-moc.md';moc.symlink_to(untouched)
    with pytest.raises(ValueError): notyaz.write_albums(vault,[],[],'',False,[1960])
    moc.unlink()
    (target/'2026-11_muzik-kesif_yabanci-albumler.md').symlink_to(untouched)
    p=notyaz.write_albums(vault,[],[],'',False,[1960],TODAY)
    assert p.stem.endswith('-2') and untouched.read_text()=='unchanged'


@pytest.mark.parametrize('separator',[' & ',' and ',' ve ', ', ',' feat. ',' ft. ',' x ',' with ',' / '])
def test_common_names_and_distinct_reasons(separator):
    owned=[{'name':'One'},{'name':'Two'}]
    assert not album.personal_allowed('One'+separator+'Two',NEW,owned,set())
    assert album.personal_allowed('One'+separator+'Three',NEW,owned,set())
    a=Aday('New',NEW)
    for i,name in enumerate(['One'+separator+'Two','One','Three','Four']):
        a.add({'name':name,'albums':1},'LB',1-i/10)
    assert album.reasons(a)=='One, Three, Four'


def test_acquire_resume_per_album_and_prior(cache):
    class MB:
        calls=0
        def group(self,mbid):
            self.calls+=1
            if mbid==OTHER: raise RuntimeError('interrupted')
            return {'id':mbid,'title':'Album','first-release-date':'1970','releases':['release'],
                    'artist-credit':[{'artist':{'id':SEED,'name':'Artist'}}]}
        def artist(self,mbid): return {'country':'TR'}
    class DC:
        def album(self,group,name): return 42, {'country':'Turkey','community':{'rating':{'average':4.5,'count':40}}}
    mb=MB();dc=DC()
    a=acquire(NEW,mb,dc,cache)
    with pytest.raises(RuntimeError): acquire(OTHER,mb,dc,cache)
    assert acquire(NEW,mb,dc,cache)==a and mb.calls==2
    assert cache.album_prior(True)==4.5 and cache.album_prior(False)==3.8
    assert cache.get('album-v2:'+OTHER)==(False,None)


def test_settings_defaults_and_invalid_values(caplog):
    assert ayarlar.read({})==ayarlar.DEFAULTS
    bad={k:'broken' for k in ayarlar.DEFAULTS}
    assert ayarlar.read(bad)==ayarlar.DEFAULTS
    assert len(caplog.records)==len(bad)
    for key,value in [('YABANCI_ESIK','nan'),('YERLI_ESIK','5.1'),('DEKAD_BASLANGIC','1961'),
                      ('MB_ILISKI','2'),('YERLI_MIN_OY','0'),('BEKLETME_AY','-1')]:
        assert ayarlar.read({key:value})[key]==ayarlar.DEFAULTS[key]
    assert ayarlar.read({'YABANCI_KANON':'0','MB_ILISKI':'1'})['YABANCI_KANON']==0


def test_new_album_type_filter_and_pagination(cache):
    def route(url,p):
        if '/release-group/' in url:
            return 200, {'primary-type':'Album','secondary-types':['Live']}
        def group(i,secondary): return {'id':i,'primary-type':'Album','secondary-types':secondary}
        return 200, {'release-count':3, 'releases':[
            {'id':'r1','status':'Official','release-group':group('g1',[])},
            {'id':'r2','status':'Official','release-group':group('g2',['Compilation'])}] if p['offset']==0 else
            [{'id':'r3','status':'Promotion','release-group':group('g3',[])}]}
    mb=MusicBrainz(Http(cache,'test@example.com',FakeSession(route)))
    assert mb.albums(NEW)==[{'id':'g1','primary-type':'Album','secondary-types':[],'releases':['r1']}]
    assert mb.group(OTHER) is None


def test_http_discogs_remaining_headers(cache,monkeypatch):
    waits=[]
    session=FakeSession(lambda u,p:(200,{}))
    original=session.get
    def get(*args,**kwargs):
        r=original(*args,**kwargs);r.headers['X-Discogs-Ratelimit-Remaining']='0';return r
    session.get=get
    monkeypatch.setattr('cratedigger.http.time.monotonic',lambda:100)
    monkeypatch.setattr('cratedigger.http.time.sleep',waits.append)
    http=Http(cache,'test@example.com',session)
    http.get('https://api.discogs.com/one');http.get('https://api.discogs.com/two')
    assert waits==[0,60] and http.discogs_remaining==0


@pytest.mark.parametrize('failure',[None, 'similar-artists', 'popularity'])
def test_run_fake_only_two_notes_dry_and_cached(tmp_path,cache,monkeypatch,caplog,failure):
    monkeypatch.setattr(kanon,'SITEWIDE_ENABLED',True)
    monkeypatch.setattr(kanon,'TURKISH_ENABLED',False)
    def route(url,p):
        if failure and failure in url: return 503, {'error':'private-secret'}
        if 'getArtists' in url: data={'artists':{'index':[{'artist':[{'id':'a','name':'Seed','musicBrainzId':SEED}]}]}}
        elif 'getArtist.' in url: data={'artist':{}}
        elif 'getAlbumList2' in url: data={'albumList2':{'album':[]}}
        elif '/similar-artists/' in url: return 200,[{'name':'New','artist_mbid':OTHER,'score':10}]
        elif '/popularity/' in url: return 200,[{'artist_mbid':OTHER,'total_user_count':0}]
        elif '/sitewide/' in url: return 200,{'payload':{'release_groups':[{'release_group_mbid':NEW}]}}
        elif '/release-group/' in url: return 200,{'id':NEW,'title':'Album','primary-type':'Album','secondary-types':[],
            'first-release-date':'1970','artist-credit':[{'artist':{'id':OTHER,'name':'New'}}],
            'relations':[{'url':{'resource':'https://discogs.com/master/42'}}]}
        elif url.endswith('/release'):
            if 'artist' in p: return 200,{'release-count':0,'releases':[]}
            return 200,{'releases':[{'id':'r1','status':'Official'}]}
        elif '/artist/' in url: return 200,{'country':'GB'}
        elif '/masters/' in url: return 200,{'main_release':10}
        elif '/releases/' in url: return 200,{'community':{'rating':{'average':4.8,'count':100}}}
        else: raise AssertionError(url)
        return 200,{'subsonic-response':{'status':'ok',**data}}
    session=FakeSession(route);http=Http(cache,'test@example.com',session)
    vault=tmp_path/'vault';vault.mkdir()
    env={'OBSIDIAN_DIR':str(vault),'NAVIDROME_URL':'https://nav.local','NAVIDROME_USER':'user',
         'NAVIDROME_PASS':'fake','DISCOGS_TOKEN':'fake'}
    assert len(run(http,cache,env,dry=True))==1
    assert list(vault.iterdir())==[]
    before=sum('nav.local' not in url and not (failure and failure in url) for url,_ in session.calls)
    assert len(run(http,cache,env))==1
    assert sum('nav.local' not in url and not (failure and failure in url) for url,_ in session.calls)==before
    assert len(list((vault/notyaz.SUBDIR).glob('*albumler.md')))==2
    assert NEW in cache.blocked_albums(date.today(),3)
    assert run(http,cache,env,dry=True)==[]
    assert 'private-secret' not in caplog.text
    if failure == 'popularity':
        assert sum('ceza uygulanmadı' in r.getMessage() for r in caplog.records)==3


@pytest.mark.parametrize('script,command',[('calistir.sh','compose run --rm cratedigger --kuru'),('guncelle.sh','compose build')])
def test_bash_sudo_branch_and_exit_codes(tmp_path,script,command):
    repo=Path(__file__).resolve().parents[1]
    subprocess.run(['bash','-n',str(repo/script)],check=True)
    root=tmp_path/'work';root.mkdir()
    path=root/script;path.write_bytes((repo/script).read_bytes());path.chmod(0o755)
    bindir=tmp_path/'bin';bindir.mkdir()
    log=tmp_path/'calls'
    def stub(name,body):
        p=bindir/name;p.write_text('#!/bin/sh\n'+body+'\n');p.chmod(0o755)
    stub('id','echo "${FAKE_UID:-1}"')
    stub('sudo','printf "%s\\n" "$*" >> "$CALL_LOG"; exit 23')
    env=os.environ|{'PATH':str(bindir)+':'+os.environ['PATH'],'CALL_LOG':str(log)}
    r=subprocess.run([str(path),'--kuru'],env=env,capture_output=True)
    assert r.returncode==23 and log.read_text().strip()==str(path)+' --kuru'
    assert not (root/'data').exists()
    stub('docker','printf "%s\\n" "$*" >> "$CALL_LOG"; exit 17')
    stub('sudo','printf "%s\\n" "$*" >> "$CALL_LOG"; exit 0')
    log.write_text('')
    r=subprocess.run([str(path),'--kuru'],env=env|{'FAKE_UID':'0'},capture_output=True)
    assert r.returncode==17 and command in log.read_text()
    assert 'cratedigger - ' in (root/'data/zamanlayici.log').read_text()
    if script=='guncelle.sh':
        assert re.search(r'-u \S+ git pull --ff-only',log.read_text())
        stub('sudo','exit 9')
        log.write_text('')
        r=subprocess.run([str(path)],env=env|{'FAKE_UID':'0'})
        assert r.returncode==9 and not log.read_text()


def test_canon_subsource_shapes_failure_and_top600(cache,caplog):
    assert kanon.safe('test',lambda: (_ for _ in ()).throw(ValueError())) == []
    assert 'kapatıldı' in caplog.text
    class MB:
        def turkish_artists(self): return [{'id':str(i)} for i in range(605)]
    class HTTP:
        def post(self,url,body):
            return [{'artist_mbid':m,'total_user_count':int(m)} for m in body['artist_mbids']]
    rows=kanon.artists(MB(),HTTP(),cache)
    assert len(rows)==600 and rows[0]['id']=='604' and rows[-1]['id']=='5'
    class Bad:
        def get(self,*args): return {'payload':{'release_groups':[{}]}}
    with pytest.raises(ValueError): kanon.sitewide(Bad())


def test_inventory_pagination_and_release_group_resolution(cache):
    from cratedigger.navidrome import Navidrome
    from cratedigger.tur import inventory_groups
    calls=[]
    def route(url,p):
        calls.append((url,p))
        if '/ws/2/release/' in url:
            return 200,{'release-group':{'id':NEW}}
        if 'getArtists' in url: data={'artists':{}}
        else:
            page=[{'id':str(i),'musicBrainzId':OTHER} for i in range(500)] if p['offset']==0 else [{'id':'500','name':'Last'}]
            data={'albumList2':{'album':page}}
        return 200,{'subsonic-response':{'status':'ok',**data}}
    http=Http(cache,'test@example.com',FakeSession(route))
    nav=Navidrome(http,'https://nav.local','user','fake')
    assert nav.library()==([],501)
    assert [p['offset'] for u,p in calls if 'getAlbumList2' in u]==[0,500]
    inventory_groups(nav.albums,MusicBrainz(http))
    assert nav.albums[0]['releaseGroupMbid']==NEW
    assert sum('/ws/2/release/' in u for u,p in calls)==1
