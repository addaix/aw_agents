"""Starting the download agent for Claude Desktop, and adding it to its settings.

Every settings file here is in a temporary folder.
"""

import json
import os
import subprocess
import sys

import pytest

MODULE = 'aw_agents.agents.download.agent'
HELLO = {
    'jsonrpc': '2.0',
    'id': 1,
    'method': 'initialize',
    'params': {
        'protocolVersion': '2024-11-05',
        'capabilities': {},
        'clientInfo': {'name': 'test', 'version': '0'},
    },
}


@pytest.fixture
def home(tmp_path):
    return tmp_path / 'home'


@pytest.fixture
def settings(home):
    """Where Claude Desktop's settings are for a user whose home is `home`."""
    folder = home / 'Library' / 'Application Support' / 'Claude'
    if os.name == 'nt':
        folder = home / 'Claude'
    folder.mkdir(parents=True)
    return folder / 'claude_desktop_config.json'


def _run(home, *args, text=''):
    env = os.environ | {k: str(home) for k in ('HOME', 'APPDATA', 'USERPROFILE')}
    return subprocess.run(
        [sys.executable, '-m', MODULE, *args],
        input=text,
        env=env | {'PYTHONIOENCODING': 'utf-8'},
        capture_output=True,
        encoding='utf-8',
        timeout=60,
    )


def _servers(settings):
    return json.loads(settings.read_text(encoding='utf-8'))['mcpServers']


@pytest.mark.parametrize('args', [(), ('--mcp',)])
def test_the_server_leaves_the_settings_alone_and_speaks_only_the_protocol(
    home, settings, args
):
    pytest.importorskip('py2mcp')
    mine = '{"mcpServers": {"download": {"command": "/my/python", "args": ["x.py"]}}}'
    settings.write_text(mine)
    done = _run(home, *args, text=json.dumps(HELLO) + '\n')
    assert settings.read_text() == mine
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a['id'] for a in answers] == [1], done.stderr


def test_the_server_makes_no_settings(home, settings):
    pytest.importorskip('py2mcp')
    _run(home, '--mcp')
    assert not settings.exists()


def test_install_adds_the_server_with_this_python(home, settings):
    settings.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "x"}}}')
    done = _run(home, '--install')
    assert done.returncode == 0, done.stderr
    servers = _servers(settings)
    assert servers['other'] == {'command': 'x'}
    assert servers['download']['command'] == sys.executable
    assert os.path.isfile(servers['download']['args'][0])
    assert json.loads(settings.read_text())['theme'] == 'dark'


def test_install_makes_the_settings_when_there_are_none(home, settings):
    assert _run(home, '--install').returncode == 0
    assert list(_servers(settings)) == ['download']


def test_install_keeps_what_else_the_entry_says(home, settings):
    entry = {'command': 'python', 'args': ['old.py'], 'env': {'A': 'secret'}}
    settings.write_text(json.dumps({'mcpServers': {'download': entry}}))
    done = _run(home, '--install')
    installed = _servers(settings)['download']
    assert installed['command'] == sys.executable and installed['env'] == entry['env']
    assert 'old.py' in done.stdout  # what it replaced can be put back
    assert 'secret' not in done.stdout + done.stderr


def test_install_does_not_touch_settings_it_cannot_read(home, settings):
    settings.write_text('{ not json')
    done = _run(home, '--install')
    assert done.returncode == 1
    assert settings.read_text() == '{ not json'


@pytest.mark.parametrize('others', [('--mcp',), ('--api',), ('--mcp', '--api')])
def test_install_goes_alone(home, settings, others):
    assert _run(home, '--install', *others).returncode != 0
    assert not settings.exists()
