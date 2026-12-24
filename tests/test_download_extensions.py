"""The extension a download gets, and the small print of its name.

Every response here comes from a server on this machine.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aw_agents.agents.download import download_core
from aw_agents.agents.download.download_core import DownloadEngine, _numbered

TEXT = 'text/plain; charset=utf-8'
BYTES = 'application/octet-stream'
ZWNJ = '\u200c'


@pytest.fixture
def download(tmp_path):
    """``download(target, *headers, body=..., **kwargs)`` -> the path of the file saved."""

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            for name, value in self.server.headers:
                self.send_header(name, value)
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(self.server.body)

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()

    def download(target, *headers, body=b'a,b\n1,2\n', engine=None, **kwargs):
        server.headers, server.body = headers, body
        engine = engine or DownloadEngine(default_download_dir=tmp_path / 'downloads')
        url = f'http://127.0.0.1:{server.server_port}{target}'
        return Path(engine.download(url, **kwargs)['path'])

    yield download
    server.shutdown()
    server.server_close()


def _type(value):
    return ('Content-Type', value)


def _named(value):
    return ('Content-Disposition', value)


@pytest.fixture(params=['router', 'no router'])
def with_and_without_router(request, monkeypatch):
    if request.param == 'no router':
        monkeypatch.setattr(download_core, '_ExtensionRouter', None)


# --- the extension ----------------------------------------------------------


@pytest.mark.parametrize('content_type', [TEXT, BYTES, 'binary/octet-stream'])
@pytest.mark.parametrize(
    'name',
    [
        'data.csv',
        'module.py',
        'config.yaml',
        'notes.ipynb',
        'map.geojson',
        'a.parquet',
        'index.php',
    ],
)
def test_the_address_gives_the_extension_when_the_type_says_little(
    download, with_and_without_router, name, content_type
):
    suffix = Path(name).suffix
    assert download(f'/raw/{name}', _type(content_type)).name == name
    path = download(f'/raw/{name}', _type(content_type), body=b'other', context='My data')
    assert path.name == 'My_data' + suffix


def test_the_name_the_server_sends_gives_the_extension_too(
    download, with_and_without_router
):
    headers = _type(TEXT), _named('attachment; filename="data.tsv"')
    assert download('/get?id=1', *headers).name == 'data.tsv'
    assert download('/get?id=1', *headers, body=b'x', context='Mine').name == 'Mine.tsv'
    assert download('/old.csv', *headers, body=b'y', context='Old').name == 'Old.tsv'


@pytest.mark.parametrize(
    'target, content_type, extension',
    [
        ('/export.php', 'text/csv', '.csv'),
        ('/export.aspx', 'application/zip', '.zip'),
        ('/list.do', 'application/pdf', '.pdf'),
        ('/v1.2', TEXT, '.txt'),
        ('/LICENSE', TEXT, '.txt'),
        ('/get', 'application/pdf', '.pdf'),
    ],
)
def test_the_type_gives_the_extension_when_the_address_names_no_file(
    download, with_and_without_router, target, content_type, extension
):
    path = download(target, _type(content_type), context='Mine')
    assert path.name == 'Mine' + extension


def test_the_content_still_gives_the_extension():
    engine = DownloadEngine()
    found = engine._detect_extension('https://e.org/get', BYTES, content=b'%PDF-1.5')
    assert found == '.pdf'


def test_a_router_of_ones_own_has_the_last_word(download, tmp_path):
    router = download_core._ExtensionRouter()
    engine = DownloadEngine(
        default_download_dir=tmp_path,
        extension_router=router.with_prepended_strategy(
            lambda ctx: '.log' if 'special' in ctx.url else None
        ),
    )
    path = download('/special/data.csv', _type(TEXT), engine=engine)
    assert path.name == 'data.log'


# --- the name ---------------------------------------------------------------


def test_an_empty_filename_is_no_filename(download):
    path = download(f'/{"x" * 300}.pdf', _type('application/pdf'), filename='')
    assert path.name.endswith('x.pdf') and len(path.name) == 255


@pytest.mark.parametrize('extension', ['.tar.gz', '.bin', '.pdf'])
def test_a_shortened_name_keeps_its_whole_extension(download, extension):
    name = 'x' * 255 + extension
    path = download('/get', _type(BYTES), _named(f'attachment; filename="{name}"'))
    assert path.name == 'x' * (255 - len(extension)) + extension


def test_a_numbered_name_keeps_its_whole_extension():
    assert _numbered('x' * 248 + '.tar.gz', 2) == 'x' * 246 + '_2.tar.gz'


@pytest.mark.parametrize(
    'context, name',
    [
        ('a\x07b\x1bc', 'abc'),
        ('a\u200bb\u202ec\ufeffd', 'abcd'),
        ('one\ttwo\nthree', 'one_two_three'),
        (f'می{ZWNJ}خواهم', f'می{ZWNJ}خواهم'),
        ('क्\u200dष', 'क्\u200dष'),
        ('\u200b.\u200d.hidden\u200d', 'hidden'),
        ('naïve 文 🎉', 'naïve_文_🎉'),
    ],
)
def test_a_context_keeps_only_what_can_be_read(download, context, name):
    assert download('/a.csv', _type(TEXT), context=context).name == name + '.csv'


def test_a_context_that_cannot_be_read_names_nothing(download):
    assert download('/a.csv', _type(TEXT), context='\u200d\u200b').name == 'a.csv'


def test_a_subfolder_in_the_filename_is_made(download, tmp_path):
    path = download('/get', _type('application/pdf'), filename='sub/deep/report')
    assert path == tmp_path / 'downloads' / 'sub' / 'deep' / 'report.pdf'


def test_a_refused_filename_makes_no_folder(download, tmp_path):
    for name in ('../out/report', 'sub/../../out/report'):
        with pytest.raises(RuntimeError, match='outside'):
            download('/get', _type('application/pdf'), filename=name)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    'disposition, name',
    [
        ("attachment; filename=\"a.pdf\"; filename*=UTF-8''%C3%A9.pdf", 'é.pdf'),
        ("attachment; filename*=UTF-8''%C3%A9.pdf; filename=\"a.pdf\"", 'é.pdf'),
        ("attachment; filename=\"a.pdf\"; filename*=UTF-8''", 'a.pdf'),
        ("attachment; filename=\"a.pdf\"; filename*=UTF-8''..", 'a.pdf'),
    ],
)
def test_the_extended_name_of_the_server_comes_first(download, disposition, name):
    assert download('/get', _type('application/pdf'), _named(disposition)).name == name


@pytest.mark.parametrize('second', ['attachment; filename="b.pdf"', 'inline', ''])
def test_the_first_of_two_names_of_the_server_counts(download, second):
    path = download(
        '/get',
        _type('application/pdf'),
        _named('attachment; filename=a.pdf'),
        _named(second),
    )
    assert path.name == 'a.pdf'
