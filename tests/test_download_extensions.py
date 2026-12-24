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
            if self.command == 'HEAD' and not self.server.takes_head:
                self.send_error(405)
                return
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

    def download(
        target, *headers, body=b'a,b\n1,2\n', engine=None, takes_head=True, **kwargs
    ):
        server.headers, server.body, server.takes_head = headers, body, takes_head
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
        ('/get.xhtml', 'application/zip', '.zip'),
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


XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@pytest.mark.parametrize(
    'target, content_type, server_name, extension',
    [
        ('/export.php', 'text/csv', 'report.csv', '.csv'),
        ('/Export.aspx', XLSX, 'report.xlsx', '.xlsx'),
        ('/export.php', 'application/x-unknown', 'report.dta', '.dta'),
        ('/export.php', BYTES, 'report.dta', '.dta'),
    ],
)
def test_a_server_page_that_names_the_file_gives_its_extension(
    download, with_and_without_router, target, content_type, server_name, extension
):
    named = _named(f'attachment; filename="{server_name}"')
    path = download(target, _type(content_type), named, context='Mine')
    assert path.name == 'Mine' + extension


@pytest.mark.parametrize(
    'target, server_name, name',
    [
        ('/tags/v2.0-beta', '', 'Notes.txt'),
        ('/Mr.Smith_bio', '', 'Notes.txt'),
        ('/x.csv', 'Dr.Smith notes', 'Notes.csv'),
        ('/x.7z', '', 'Notes.7z'),
        ('/x.safetensors', '', 'Notes.safetensors'),
    ],
)
def test_a_dot_within_a_name_starts_no_extension(
    download, with_and_without_router, target, server_name, name
):
    headers = [_type(TEXT)]
    if server_name:
        headers.append(_named(f'attachment; filename="{server_name}"'))
    assert download(target, *headers, context='Notes').name == name


@pytest.mark.parametrize('takes_head', [True, False])
@pytest.mark.parametrize(
    'name', ['LICENSE-2.0', 'v1.2', 'git.1', 'part.x_t', 'm.3dm', 'hg38.2bit']
)
def test_plain_text_adds_nothing_to_how_a_name_ends(
    download, with_and_without_router, name, takes_head
):
    assert download(f'/{name}', _type(TEXT), takes_head=takes_head).name == name
    if takes_head:  # which is where the server's name is read
        named = _named(f'attachment; filename="{name}"')
        assert download('/get', _type(TEXT), named).name == name


@pytest.mark.parametrize('name', ['x.zip.001', 'x.tar.gz.001'])
def test_a_piece_of_an_archive_keeps_its_name(download, with_and_without_router, name):
    for start in (b'PK\x03\x04', b'\x1f\x8b'):
        path = download(f'/{name}', _type(BYTES), body=start, force_redownload=True)
        assert path.name == name


@pytest.mark.parametrize('takes_head', [True, False])
@pytest.mark.parametrize(
    'target, content_type, extension',
    [
        ('/pdf/2103.00020', 'application/pdf', '.pdf'),
        ('/data/v2.0-beta', 'text/csv', '.csv'),
        ('/man/git.1', TEXT, '.txt'),
    ],
)
def test_no_piece_of_the_address_gets_into_a_context(
    download, with_and_without_router, target, content_type, extension, takes_head
):
    headers = _type(content_type)
    path = download(target, headers, context='ML Paper', takes_head=takes_head)
    assert path.name == 'ML_Paper' + extension
    whole = download(target, headers, body=b'x', takes_head=takes_head).name
    assert whole.startswith(Path(target).name)


def test_a_paper_without_a_type_is_told_by_its_content(download):
    kwargs = {'body': b'%PDF-1.5', 'context': 'ML Paper'}
    assert download('/pdf/2103.00020', _type(BYTES), **kwargs).name == 'ML_Paper.pdf'


@pytest.mark.parametrize(
    'name, content_type, start',
    [
        ('r.docx', BYTES, b'PK\x03\x04'),
        ('r.xlsx', XLSX, b'PK\x03\x04'),
        ('p.whl', BYTES, b'PK\x03\x04'),
        ('a.tgz', BYTES, b'\x1f\x8b'),
        ('r.docx', 'application/zip', b'PK\x03\x04'),
        ('a.tgz', 'application/gzip', b'\x1f\x8b'),
    ],
)
def test_a_file_that_is_a_zip_inside_keeps_its_extension(
    download, with_and_without_router, name, content_type, start
):
    named = _named(f'attachment; filename="{name}"')
    assert download('/get', _type(content_type), named, body=start).name == name


def test_the_type_is_named_as_the_router_names_it(download):
    assert download('/feed.php', _type('application/xml')).name == 'feed.xml'


def test_the_content_still_gives_the_extension(download):
    path = download('/get', _type(BYTES), body=b'%PDF-1.5')
    assert path.name == 'get.pdf'
    engine = DownloadEngine()
    found = engine._detect_extension('https://e.org/get', BYTES, content=b'%PDF-1.5')
    assert found == '.pdf'
    found = engine._detect_extension('https://e.org/get', BYTES, content=b'PK\x03\x04')
    assert found == '.zip'


@pytest.mark.parametrize(
    'target, content_type, extension',
    [
        ('/data.csv', TEXT, '.log'),
        ('/data.csv', TEXT, '.txt'),  # what the type says
        ('/x.php', 'text/html', '.php'),  # what the address says
    ],
)
def test_a_router_of_ones_own_has_the_last_word(
    download, tmp_path, target, content_type, extension
):
    router = download_core._ExtensionRouter()
    engine = DownloadEngine(
        default_download_dir=tmp_path,
        extension_router=router.with_prepended_strategy(lambda ctx: extension),
    )
    path = download(target, _type(content_type), engine=engine)
    assert path.name == Path(target).stem + extension


@pytest.mark.parametrize(
    'name, content_type, extension',
    [
        ('git.1', TEXT, '.txt'),
        ('LICENSE-2.0', TEXT, '.txt'),
        ('x.zip.001', 'application/zip', '.zip'),
    ],
)
def test_a_router_of_ones_own_may_add_to_how_a_name_ends(
    download, tmp_path, name, content_type, extension
):
    router = download_core._ExtensionRouter().with_prepended_strategy(
        lambda ctx: extension
    )
    engine = DownloadEngine(default_download_dir=tmp_path, extension_router=router)
    path = download(f'/{name}', _type(content_type), engine=engine)
    assert path.name == name + extension
    asked = DownloadEngine()._generate_filename(
        f'https://e.org/{name}', explicit_extension=extension
    )
    assert asked == name + extension


def test_a_router_of_ones_own_gets_the_type_as_it_was_sent(download, tmp_path):
    router = download_core._ExtensionRouter().with_prepended_strategy(
        lambda ctx: '.psv' if 'profile=Pipe' in ctx.content_type else None
    )
    engine = DownloadEngine(default_download_dir=tmp_path, extension_router=router)
    path = download('/data.csv', _type('text/csv; profile=Pipe'), engine=engine)
    assert path.name == 'data.psv'


def test_a_router_with_a_map_of_ones_own_is_followed(download, tmp_path):
    router = download_core._ExtensionRouter(content_type_map={'text/csv': '.tsv'})
    engine = DownloadEngine(default_download_dir=tmp_path, extension_router=router)
    assert download('/get', _type('text/csv'), engine=engine).name == 'get.tsv'


def test_an_extension_asked_for_comes_first(with_and_without_router):
    found = DownloadEngine()._detect_extension(
        'https://e.org/data.csv', 'text/plain', explicit_extension='log'
    )
    assert found == '.log'


# --- the name ---------------------------------------------------------------


def test_an_empty_filename_is_no_filename(download):
    path = download('/a.pdf', _type('application/pdf'), filename='', context='é' * 200)
    assert path.name == 'é' * 125 + '.pdf'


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
        _type(BYTES),
        _named('attachment; filename=a.pdf'),
        _named(second),
    )
    assert path.name == 'a.pdf'


@pytest.mark.parametrize(
    'disposition',
    [
        'attachment; filename*;filename*1',
        "attachment; filename*=idna''a.pdf",
        "attachment; filename*=undefined''a.pdf",
        "attachment; filename*=utf-7''+2AA-.pdf",
        "attachment; filename*=unicode_escape''%5Cud800.pdf",
    ],
)
def test_a_broken_name_of_the_server_stops_nothing(download, disposition):
    headers = _type('application/pdf'), _named(disposition)
    assert download('/get', *headers, filename='mine.pdf').name == 'mine.pdf'
    path = download('/get', *headers, body=b'other')
    assert path.suffix == '.pdf' and path.stat().st_size == 5
