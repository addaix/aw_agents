"""Where a download is written: a clean name, inside the download folder.

Every response here comes from a server on this machine.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aw_agents.agents.download.download_core import DownloadEngine

BODY = b'demo bytes'


@pytest.fixture
def folder(tmp_path):
    """The download folder, deep enough for a relative name to stay in `tmp_path`."""
    folder = tmp_path / 'a' / 'b' / 'downloads'
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def server():
    """A local server: set `disposition` and `content_type` to choose its headers."""

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.send_header('Content-Type', server.content_type)
            if server.disposition is not None:
                self.send_header('Content-Disposition', server.disposition)
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(BODY)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    server.disposition = None
    server.content_type = 'application/octet-stream'
    server.url = f'http://127.0.0.1:{server.server_port}/from_url.dat'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def _files_under(root: Path) -> set:
    return {p for p in root.rglob('*') if p.is_file()}


def _download(server, folder, **kwargs) -> Path:
    result = DownloadEngine(default_download_dir=folder).download(server.url, **kwargs)
    return Path(result['path'])


@pytest.mark.parametrize(
    'disposition, name',
    [
        ('attachment; filename="report.pdf"', 'report.pdf'),
        ('attachment; filename=report.pdf', 'report.pdf'),
        ('attachment; filename=report.pdf; size=10', 'report.pdf'),
        ('attachment; filename=my report.pdf; size=10', 'my_report.pdf'),
        ('attachment; FILENAME="report.pdf"', 'report.pdf'),
        ("attachment; filename*=UTF-8''my%20report.pdf", 'my_report.pdf'),
        ('attachment; filename="../report.pdf"', 'report.pdf'),
        ('attachment; filename="../../x/report.pdf"', 'report.pdf'),
        ('attachment; filename=../report.pdf', 'report.pdf'),
        ('attachment; filename="..\\..\\report.pdf"', 'report.pdf'),
        ('attachment; filename="C:\\x\\report.pdf"', 'report.pdf'),
        ("attachment; filename*=UTF-8''..%2F..%2Freport.pdf", 'report.pdf'),
        ("attachment; filename*=UTF-8''..%5C..%5Creport.pdf", 'report.pdf'),
        ("attachment; filename*=UTF-8''re%00po%0Art.pdf", 'report.pdf'),
        ('attachment; filename="re:po*rt?.pdf"', 're_po_rt_.pdf'),
        ('attachment; filename=".report.pdf"', 'report.pdf'),
        ('attachment; filename="._report.pdf"', 'report.pdf'),
    ],
)
def test_server_name_is_reduced_to_a_clean_last_part(
    server, folder, tmp_path, disposition, name
):
    server.disposition = disposition
    path = _download(server, folder)
    assert path == folder / name
    assert path.read_bytes() == BODY
    assert _files_under(tmp_path) == {path}


def test_absolute_server_name_is_reduced_too(server, folder, tmp_path):
    server.disposition = f'attachment; filename="{tmp_path}/elsewhere.pdf"'
    path = _download(server, folder)
    assert path == folder / 'elsewhere.pdf'
    assert _files_under(tmp_path) == {path}


@pytest.mark.parametrize(
    'disposition',
    [
        None,
        'attachment',
        'attachment; filename=',
        'attachment; filename="../"',
        'attachment; filename=".."',
        'attachment; filename="..."',
        'attachment; filename="???"',
    ],
)
def test_url_names_the_file_when_the_server_does_not(
    server, folder, tmp_path, disposition
):
    server.disposition = disposition
    path = _download(server, folder)
    assert path.parent == folder and path.stem == 'from_url'
    assert _files_under(tmp_path) == {path}


def test_context_wins_over_the_server_name(server, folder):
    server.disposition = 'attachment; filename="q3.pdf"'
    server.content_type = 'application/pdf'
    assert _download(server, folder, context='Sales report').name == 'Sales_report.pdf'


def test_server_name_gives_the_extension_when_nothing_else_does(server, folder):
    server.disposition = 'attachment; filename="q3.parquet"'
    assert _download(server, folder, context='Sales').name == 'Sales.parquet'


def test_odd_extensions_are_not_used(server, folder):
    server.disposition = f'attachment; filename="q3.{"x" * 190}"'
    assert _download(server, folder, context='c' * 100).name == 'c' * 100 + '.bin'
    server.disposition = None
    server.url = server.url.replace('.dat', '.pdf:stream')
    assert ':' not in _download(server, folder).name


@pytest.mark.parametrize('exists', [True, False])
def test_a_link_out_of_the_folder_is_not_followed(server, folder, tmp_path, exists):
    outside = tmp_path / 'outside.pdf'
    if exists:
        outside.write_bytes(b'mine')
    try:
        (folder / 'report.pdf').symlink_to(outside)
    except OSError:
        pytest.skip('no symbolic links here')
    server.disposition = 'attachment; filename="report.pdf"'
    with pytest.raises(RuntimeError, match='outside'):
        _download(server, folder)
    assert outside.exists() is exists
    if exists:
        assert outside.read_bytes() == b'mine'


def test_download_folder_may_itself_be_a_link(server, folder, tmp_path):
    link = tmp_path / 'link'
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError:
        pytest.skip('no symbolic links here')
    server.disposition = 'attachment; filename="report.pdf"'
    assert _download(server, link) == link / 'report.pdf'
    assert (folder / 'report.pdf').read_bytes() == BODY


@pytest.mark.parametrize('name', ['mine.pdf', 'My own file.pdf'])
def test_filename_argument_is_used_as_given(server, folder, name):
    server.disposition = 'attachment; filename="other.pdf"'
    assert _download(server, folder, filename=name, context='c') == folder / name


def test_long_server_name_keeps_its_extension(server, folder):
    server.disposition = f'attachment; filename="{"x" * 240}.pdf"'
    assert _download(server, folder).name == 'x' * 240 + '.pdf'


@pytest.mark.parametrize('length', [251, 255, 1000])
def test_long_names_are_cut_before_their_extension(server, folder, length):
    server.content_type = 'application/pdf'
    server.url = server.url.replace('from_url.dat', 'x' * length)
    name = _download(server, folder).name
    assert name.endswith('x.pdf') and 200 < len(name) <= 255

    encoded = '%E6%96%87' * 200  # 200 characters, 600 bytes
    server.disposition = f"attachment; filename*=UTF-8''{encoded}"
    name = _download(server, folder).name
    assert name.endswith('文.pdf') and 200 < len(name.encode()) <= 255


def test_very_long_header_names_no_file(server, folder):
    server.disposition = 'attachment; filename="' + ';' * 20_000 + '.pdf"'
    assert _download(server, folder).stem == 'from_url'


@pytest.mark.parametrize(
    'path', ['/.mcp.json', '/a/.hidden', '/_.pdf', '/___', '/..', '/', '/%2e%2e']
)
def test_no_name_is_hidden(server, folder, tmp_path, path):
    server.url = server.url.replace('/from_url.dat', path)
    written = _download(server, folder)
    assert written.parent == folder and not written.name.startswith('.')
    assert _files_under(tmp_path) == {written}


def test_filename_argument_keeps_its_subfolder(server, folder):
    (folder / 'sub').mkdir()
    server.content_type = 'application/pdf'
    path = _download(server, folder, filename='sub/report')
    assert path == folder / 'sub' / 'report.pdf'


def test_filename_argument_stays_in_the_folder(server, folder, tmp_path):
    server.content_type = 'application/pdf'
    for name in ('../out.pdf', '../out', str(tmp_path / 'out.pdf')):
        with pytest.raises(RuntimeError, match='outside'):
            _download(server, folder, filename=name)
    assert _files_under(tmp_path) == set()
