"""A download never writes over another file, unless it is asked to.

Every response here comes from a server on this machine.
"""

import os
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aw_agents.agents.download import DownloadAgent
from aw_agents.agents.download import download_core
from aw_agents.agents.download.download_core import DownloadEngine


@pytest.fixture
def server():
    """Serves `pages[path]`; `cut` names a path whose answer stops half-way."""

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            body = server.pages[self.path]
            self.send_response(200)
            is_csv = self.path.endswith('.csv')
            kind = 'text/csv' if is_csv else 'application/octet-stream'
            self.send_header('Content-Type', kind)
            length = len(body) + (100 if self.path == server.cut else 0)
            self.send_header('Content-Length', str(length))
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(server.pages[self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    server.pages = {
        '/a/data.csv': b'from a',
        '/b/data.csv': b'from b',
        '/a/plain': b'\x00\x01',
    }
    server.cut = None
    server.url = lambda path: f'http://127.0.0.1:{server.server_port}{path}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def engine(tmp_path):
    return DownloadEngine(default_download_dir=tmp_path)


def _contents(folder: Path) -> dict:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_two_addresses_with_one_last_part_give_two_files(server, engine, tmp_path):
    first, second = engine.download_multiple(
        [server.url('/a/data.csv'), server.url('/b/data.csv')]
    )
    assert Path(first['path']) == tmp_path / 'data.csv'
    assert Path(second['path']) == tmp_path / 'data_2.csv'
    assert _contents(tmp_path) == {'data.csv': b'from a', 'data_2.csv': b'from b'}
    assert not first['warnings']
    assert any('data_2.csv' in w for w in second['warnings'])


@pytest.mark.parametrize('names', [{'context': 'My data'}, {'filename': 'mine.csv'}])
def test_a_file_that_was_there_is_kept(server, engine, tmp_path, names):
    name = 'My_data.csv' if 'context' in names else 'mine.csv'
    (tmp_path / name).write_bytes(b'precious')
    (tmp_path / name.replace('.', '_2.')).mkdir()

    path = Path(engine.download(server.url('/a/data.csv'), **names)['path'])
    assert path.name == name.replace('.', '_3.')
    assert path.read_bytes() == b'from a'
    assert (tmp_path / name).read_bytes() == b'precious'


def test_the_same_content_is_not_stored_twice(server, engine, tmp_path):
    paths = {engine.download(server.url('/a/data.csv'))['path'] for _ in range(2)}
    assert paths == {str(tmp_path / 'data.csv')}
    # also when it has a numbered name
    for _ in range(2):
        result = engine.download(server.url('/b/data.csv'))
        assert Path(result['path']).name == 'data_2.csv'
    assert len(_contents(tmp_path)) == 2


def test_force_redownload_writes_over(server, engine, tmp_path):
    (tmp_path / 'data.csv').write_bytes(b'an older, longer version')
    result = engine.download(server.url('/a/data.csv'), force_redownload=True)
    assert Path(result['path']) == tmp_path / 'data.csv'
    assert _contents(tmp_path) == {'data.csv': b'from a'}


@pytest.mark.parametrize('force', [False, True])
def test_a_file_that_cannot_be_put_in_place_leaves_nothing(
    server, engine, tmp_path, monkeypatch, force
):
    def _refuse(*args):
        raise PermissionError('in use')

    with monkeypatch.context() as m:
        m.setattr(download_core.os, 'replace', _refuse)
        for _ in range(2):
            with pytest.raises(RuntimeError):
                engine.download(server.url('/a/data.csv'), force_redownload=force)
        assert _contents(tmp_path) == {}
        (tmp_path / 'data.csv').write_bytes(b'precious')
        with pytest.raises(RuntimeError):
            engine.download(server.url('/a/data.csv'), force_redownload=force)
    assert _contents(tmp_path) == {'data.csv': b'precious'}


@pytest.mark.skipif(os.name == 'nt' or not os.getuid(), reason='POSIX, not as root')
def test_force_redownload_leaves_a_read_only_file(server, engine, tmp_path):
    (tmp_path / 'data.csv').write_bytes(b'precious')
    (tmp_path / 'data.csv').chmod(0o444)
    with pytest.raises(RuntimeError):
        engine.download(server.url('/a/data.csv'), force_redownload=True)
    assert _contents(tmp_path) == {'data.csv': b'precious'}


@pytest.mark.skipif(os.name == 'nt' or not os.getuid(), reason='POSIX, not as root')
def test_a_file_that_cannot_be_read_is_another_file(server, engine, tmp_path):
    (tmp_path / 'data.csv').write_bytes(b'from a')
    (tmp_path / 'data.csv').chmod(0)
    path = Path(engine.download(server.url('/a/data.csv'))['path'])
    assert path.name == 'data_2.csv'


def test_a_name_that_was_just_freed(tmp_path, monkeypatch):
    """Another download had the name, and has failed since."""
    part, path = tmp_path / 'part', tmp_path / 'data.csv'
    part.write_bytes(b'new')
    path.touch()
    same_content = download_core._same_content

    def _gone_meanwhile(content, candidate):
        candidate.unlink()
        return same_content(content, candidate)

    monkeypatch.setattr(download_core, '_same_content', _gone_meanwhile)
    claimed, created = download_core._claim_path(path, part)
    assert created and claimed.name == 'data_2.csv'


def test_an_empty_file_is_not_taken_for_the_same_content(server, engine, tmp_path):
    """It may be the name that another download has just taken."""
    server.pages['/a/data.csv'] = b''
    (tmp_path / 'data.csv').touch()
    path = Path(engine.download(server.url('/a/data.csv'))['path'])
    assert path.name == 'data_2.csv'


@pytest.mark.parametrize('name', ['.', './', 'sub/..', '..'])
def test_the_folder_itself_is_no_file_name(server, engine, tmp_path, name):
    folder = tmp_path / 'in'
    (folder / 'sub').mkdir(parents=True)
    for page in ('/a/plain', '/a/data.csv'):
        for force in (False, True):
            with pytest.raises((RuntimeError, ValueError)):
                engine.download(
                    server.url(page),
                    filename=name,
                    download_dir=folder,
                    force_redownload=force,
                )
    assert [p.name for p in tmp_path.iterdir()] == ['in']
    assert [p.name for p in folder.iterdir()] == ['sub']


def test_a_long_name_keeps_room_for_its_number(server, engine, tmp_path):
    name = 'x' * 251 + '.csv'
    (tmp_path / name).write_bytes(b'precious')
    path = Path(engine.download(server.url('/a/data.csv'), filename=name)['path'])
    assert len(path.name) == 255 and path.name.endswith('_2.csv')


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_force_redownload_writes_to_what_a_link_names(server, engine, tmp_path):
    (tmp_path / 'other').mkdir()
    (tmp_path / 'other' / 'real.csv').write_bytes(b'older')
    (tmp_path / 'data.csv').symlink_to(tmp_path / 'other' / 'real.csv')
    engine.download(server.url('/a/data.csv'), force_redownload=True)
    assert (tmp_path / 'data.csv').is_symlink()
    assert (tmp_path / 'other' / 'real.csv').read_bytes() == b'from a'


@pytest.mark.parametrize('force', [False, True])
def test_a_failed_download_changes_nothing(server, engine, tmp_path, force):
    server.cut = '/a/data.csv'
    (tmp_path / 'data.csv').write_bytes(b'precious')
    with pytest.raises(RuntimeError):
        engine.download(server.url('/a/data.csv'), force_redownload=force)
    assert _contents(tmp_path) == {'data.csv': b'precious'}


@pytest.mark.skipif(os.name == 'nt', reason='POSIX file modes')
def test_a_download_has_the_usual_file_mode(server, engine, tmp_path):
    usual = tmp_path / 'usual'
    usual.touch()
    path = Path(engine.download(server.url('/a/data.csv'))['path'])
    assert stat.S_IMODE(path.stat().st_mode) == stat.S_IMODE(usual.stat().st_mode)


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_link_to_the_same_content_is_not_followed(server, engine, tmp_path):
    (tmp_path / 'other').mkdir()
    (tmp_path / 'other' / 'x').write_bytes(b'from a')
    (tmp_path / 'data.csv').symlink_to(tmp_path / 'other' / 'x')
    path = Path(engine.download(server.url('/a/data.csv'))['path'])
    assert path.name == 'data_2.csv'


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_link_with_the_name_is_kept(server, engine, tmp_path):
    (tmp_path / 'data.csv').symlink_to(tmp_path / 'not_there')
    path = Path(engine.download(server.url('/a/data.csv'))['path'])
    assert path.name == 'data_2.csv'
    assert (tmp_path / 'data.csv').is_symlink()


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_only_the_final_name_is_checked_for_a_link(server, engine, tmp_path):
    folder = tmp_path / 'in'
    folder.mkdir()
    (folder / 'rep').symlink_to(tmp_path / 'elsewhere')
    result = engine.download(server.url('/a/data.csv'), filename='rep', download_dir=folder)
    assert Path(result['path']) == folder / 'rep.csv'
    (folder / 'out.csv').symlink_to(tmp_path / 'elsewhere')
    with pytest.raises(RuntimeError, match='outside the download folder'):
        engine.download(server.url('/a/data.csv'), filename='out', download_dir=folder)
    assert not (tmp_path / 'elsewhere').exists()


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_forced_download_that_fails_leaves_a_dangling_link(
    server, engine, tmp_path, monkeypatch
):
    def _refuse(*args):
        raise PermissionError('in use')

    (tmp_path / 'data.csv').symlink_to(tmp_path / 'not_there')
    monkeypatch.setattr(download_core.os, 'replace', _refuse)
    with pytest.raises(RuntimeError):
        engine.download(server.url('/a/data.csv'), force_redownload=True)
    assert (tmp_path / 'data.csv').is_symlink()
    assert not (tmp_path / 'not_there').exists()


def test_a_claimed_name_that_disappears_costs_nothing(tmp_path, monkeypatch):
    claim = download_core._claim_path

    def _gone_at_once(path, content):
        claimed, mode = claim(path, content)
        claimed.unlink()
        return claimed, mode

    monkeypatch.setattr(download_core, '_claim_path', _gone_at_once)
    path, written = download_core._save([b'new'], tmp_path / 'data.csv')
    assert written and _contents(tmp_path) == {'data.csv': b'new'}

    monkeypatch.setattr(download_core.os, 'replace', lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        download_core._save([b'other'], tmp_path / 'more.csv')
    assert _contents(tmp_path) == {'data.csv': b'new'}


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_the_file_a_link_leads_to_at_the_end_is_replaced(tmp_path):
    link, old, new = (tmp_path / name for name in ('data.csv', 'v1', 'v2'))
    old.write_bytes(b'1')
    new.write_bytes(b'2')
    link.symlink_to(old)

    def _body():
        yield b'fresh'
        link.unlink()
        link.symlink_to(new)

    assert download_core._save(_body(), link, overwrite=True) == (link, True)
    assert (old.read_bytes(), new.read_bytes(), link.is_symlink()) == (b'1', b'fresh', True)


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_link_into_a_missing_folder_stays(tmp_path):
    link = tmp_path / 'data.csv'
    link.symlink_to(tmp_path / 'no_folder' / 'data.csv')
    with pytest.raises(FileNotFoundError):
        download_core._save([b'new'], link, overwrite=True)
    assert link.is_symlink() and list(tmp_path.iterdir()) == [link]


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
@pytest.mark.parametrize('exists', [True, False])
def test_a_claimed_name_that_becomes_a_link_is_not_followed(tmp_path, monkeypatch, exists):
    claim, target = download_core._claim_path, tmp_path / 'target'
    if exists:
        target.write_bytes(b'precious')

    def _swapped(path, content):
        claimed, mode = claim(path, content)
        claimed.unlink()
        claimed.symlink_to(target)
        return claimed, mode

    monkeypatch.setattr(download_core, '_claim_path', _swapped)
    download_core._save([b'new'], tmp_path / 'data.csv')
    assert (tmp_path / 'data.csv').read_bytes() == b'new'
    assert not (tmp_path / 'data.csv').is_symlink()
    assert target.exists() is exists and (not exists or target.read_bytes() == b'precious')


def test_a_refused_download_makes_no_folder(server, engine, tmp_path):
    folder = tmp_path / 'new' / 'papers'
    with pytest.raises(RuntimeError):
        engine.download(server.url('/not/served'), download_dir=folder)
    assert not (tmp_path / 'new').exists()
    engine.download(server.url('/a/data.csv'), download_dir=folder)
    assert _contents(folder) == {'data.csv': b'from a'}


def test_a_file_that_already_holds_the_content_is_left_untouched(server, engine, tmp_path):
    for page in ('/a/data.csv', '/b/data.csv'):
        engine.download(server.url(page))
    before = {p.name: p.stat() for p in tmp_path.iterdir()}
    assert not engine.download(server.url('/a/data.csv'))['warnings']
    (said,) = engine.download(server.url('/b/data.csv'))['warnings']
    assert said.startswith('Already there as data_2.csv')
    after = {p.name: p.stat() for p in tmp_path.iterdir()}
    for name, was in before.items():
        assert (after[name].st_ino, after[name].st_mtime_ns) == (was.st_ino, was.st_mtime_ns)


# --------------------------------------------------------------------------- #
# An agent kept to its folder
# --------------------------------------------------------------------------- #


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'downloads'
    folder.mkdir()
    (tmp_path / 'outside.csv').write_bytes(b'outside')
    return folder


def _call(agent, tool, **arguments):
    return agent.execute_tool(tool, arguments)


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_link_that_comes_during_the_download_is_not_followed(
    server, folder, tmp_path, monkeypatch
):
    outside, path_inside = tmp_path / 'elsewhere', download_core._path_inside
    outside.mkdir()

    def _with_a_link(target_dir, filename):
        if not (folder / 'p').exists():
            (folder / 'p').symlink_to(outside)
        return path_inside(target_dir, filename)

    monkeypatch.setattr(download_core, '_path_inside', _with_a_link)
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()
    url = server.url('/a/data.csv')
    result = _call(agent, 'download_content', url=url, download_dir='p/new')
    assert (folder / 'p').is_symlink() and 'outside the download folder' in str(result)
    assert list(outside.iterdir()) == []


def test_a_remote_caller_stays_in_the_download_folder(server, folder, tmp_path):
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()
    url = server.url('/a/data.csv')

    inside = _call(agent, 'download_content', url=url, download_dir='papers/new')
    assert inside['success']
    assert (folder / 'papers' / 'new' / 'data.csv').read_bytes() == b'from a'

    for elsewhere in (
        '..',
        '../other',
        str(tmp_path),
        str(folder),
        'papers/../../other',
        '../made/../downloads',
        'papers\\..\\x',
        '~/x',
        'C:x',
        r'\\host\share',
    ):
        for tool, address in (
            ('download_content', {'url': url}),
            ('download_multiple', {'urls': [url]}),
        ):
            result = _call(agent, tool, download_dir=elsewhere, **address)
            assert 'outside the download folder' in str(result)
        for argument in ('download_dir', 'pattern'):
            listed = _call(agent, 'list_downloads', **{argument: elsewhere})
            assert not listed['success']
            assert 'outside the download folder' in listed['message']
        named = _call(agent, 'download_content', url=url, filename=elsewhere)
        assert not named['success']
    assert sorted(p.name for p in tmp_path.iterdir()) == ['downloads', 'outside.csv']

    assert not _call(agent, 'list_downloads', pattern='../*/../downloads/*')['success']
    for arguments in ({'pattern': 'papers/*/*'}, {'download_dir': 'papers/new'}):
        listed = _call(agent, 'list_downloads', **arguments)
        assert [f['name'] for f in listed['data']['files']] == ['data.csv']


@pytest.mark.skipif(os.name == 'nt', reason='symbolic links need a right there')
def test_a_link_does_not_lead_a_remote_caller_out(server, folder, tmp_path):
    (tmp_path / 'other').mkdir()
    (folder / 'link').symlink_to(tmp_path / 'other')
    (folder / 'file').symlink_to(tmp_path / 'outside.csv')
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()

    url = server.url('/a/data.csv')
    assert not _call(agent, 'download_content', url=url, download_dir='link')['success']
    assert _call(agent, 'list_downloads')['data']['files'] == []
    assert list((tmp_path / 'other').iterdir()) == []


def test_a_remote_caller_may_use_a_tilde_in_a_name(server, folder):
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()
    url = server.url('/a/data.csv')
    assert _call(agent, 'download_content', url=url, filename='~draft.csv')['success']
    (folder / '.x.part').touch()
    listed = _call(agent, 'list_downloads')['data']['files']
    assert [f['name'] for f in listed] == ['~draft.csv']


def test_the_tools_say_where_a_caller_may_write(folder):
    agent = DownloadAgent(default_download_dir=folder)
    for each, words in (
        (agent, '~/Downloads'),
        (agent.for_remote_callers(), 'inside the download folder'),
    ):
        for tool in each.get_tools():
            described = tool['parameters']['properties']['download_dir']['description']
            assert words in described


def test_the_agent_itself_is_not_limited(server, folder, tmp_path):
    agent = DownloadAgent(default_download_dir=folder)
    agent.for_remote_callers()
    result = _call(
        agent,
        'download_content',
        url=server.url('/a/data.csv'),
        download_dir=str(tmp_path / 'other'),
    )
    assert Path(result['data']['path']) == tmp_path / 'other' / 'data.csv'


@pytest.mark.skipif(os.name == 'nt', reason='a colon names a stream of a file there')
@pytest.mark.parametrize('name', ['10:30.csv', '1:1 notes.csv'])
def test_a_colon_may_be_in_a_name(server, folder, name):
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()
    url = server.url('/a/data.csv')
    assert _call(agent, 'download_content', url=url, filename=name)['success']
    assert (folder / name).read_bytes() == b'from a'
    for elsewhere in ('1:/../../x.csv', '/:x.csv', '\\:x.csv'):
        assert not _call(agent, 'download_content', url=url, filename=elsewhere)['success']


def test_only_unfinished_downloads_are_not_listed(folder):
    for name in ('.hid.csv', 'x.part', '.abc.part'):
        (folder / name).touch()
    agent = DownloadAgent(default_download_dir=folder).for_remote_callers()
    listed = _call(agent, 'list_downloads')['data']['files']
    assert [f['name'] for f in listed] == ['.hid.csv', 'x.part']
