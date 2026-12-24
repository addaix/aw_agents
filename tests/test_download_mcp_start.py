"""Starting the download agent for Claude Desktop, and adding it to its settings.

Every settings file here is in a temporary folder.
"""

import json
import os
import subprocess
import sys

import pytest

MODULE = "aw_agents.agents.download.agent"
HELLO = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


@pytest.fixture
def settings(home):
    """Where Claude Desktop's settings are for a user whose home is `home`."""
    folder = home / "Library" / "Application Support" / "Claude"
    if os.name == "nt":
        folder = home / "Claude"
    folder.mkdir(parents=True)
    return folder / "claude_desktop_config.json"


def _run(home, *args, text="", modules=""):
    """Run the agent with a home of its own; `modules` is a folder to import from first."""
    homes = ("HOME", "APPDATA", "USERPROFILE", "XDG_CONFIG_HOME")
    env = os.environ | {k: str(home) for k in homes}
    path = os.pathsep.join(filter(None, [str(modules), env.get("PYTHONPATH")]))
    # unbuffered: a stray word on standard output is seen even if the server is stopped
    env |= {"PYTHONPATH": path, "PYTHONUNBUFFERED": "1"}
    return subprocess.run(
        [sys.executable, "-m", MODULE, *args],
        input=text,
        env=env | {"PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


def _servers(settings):
    return json.loads(settings.read_text(encoding="utf-8"))["mcpServers"]


@pytest.mark.parametrize("args", [(), ("--mcp",)])
def test_the_server_leaves_the_settings_alone_and_speaks_only_the_protocol(
    home, settings, args
):
    pytest.importorskip("py2mcp")
    mine = '{"mcpServers": {"download": {"command": "/my/python", "args": ["x.py"]}}}'
    settings.write_text(mine)
    done = _run(home, *args, text=json.dumps(HELLO) + "\n")
    assert settings.read_text() == mine
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a["id"] for a in answers] == [1], done.stderr


def test_the_server_makes_no_settings(home, settings):
    pytest.importorskip("py2mcp")
    _run(home, "--mcp")
    assert not settings.exists()


@pytest.fixture
def mcp(tmp_path):
    """A folder with a stand-in for py2mcp, so that `--install` can be tried without it."""
    folder = tmp_path / "modules"
    folder.mkdir()
    (folder / "py2mcp.py").write_text("def mk_mcp_server(*args, **kwargs):\n    pass\n")
    return folder


def test_install_adds_the_server_with_this_python(home, settings, mcp):
    settings.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "x"}}}')
    done = _run(home, "--install", modules=mcp)
    assert done.returncode == 0, done.stdout + done.stderr
    assert str(settings) in done.stdout
    servers = _servers(settings)
    assert servers["other"] == {"command": "x"}
    assert servers["download"]["command"] == sys.executable
    assert os.path.isfile(servers["download"]["args"][0])
    assert json.loads(settings.read_text())["theme"] == "dark"


def test_install_makes_the_settings_when_there_are_none(home, settings, mcp):
    assert _run(home, "--install", modules=mcp).returncode == 0
    assert list(_servers(settings)) == ["download"]


def test_install_updates_its_own_entry_and_shows_nothing_of_it(home, settings, mcp):
    entry = {
        "command": "python",
        "args": ["/old/aw_agents/agents/download/agent.py", "--key", "secret-1"],
        "env": {"A": "secret-2"},
    }
    settings.write_text(json.dumps({"mcpServers": {"download": entry}}))
    done = _run(home, "--install", modules=mcp)
    assert done.returncode == 0, done.stdout + done.stderr
    installed = _servers(settings)["download"]
    assert installed["command"] == sys.executable and installed["env"] == entry["env"]
    assert installed["args"] != entry["args"]
    assert "secret" not in done.stdout + done.stderr


@pytest.mark.parametrize(
    "entry",
    [
        {"command": "npx", "args": ["mcp-remote", "--header", "Bearer secret"]},
        {"type": "http", "url": "https://e.org", "headers": {"A": "secret"}},
        {"command": "secret"},
        "secret",
    ],
)
def test_install_leaves_another_server_of_that_name_alone(home, settings, mcp, entry):
    before = json.dumps({"mcpServers": {"download": entry}})
    settings.write_text(before)
    done = _run(home, "--install", modules=mcp)
    assert done.returncode == 1
    assert settings.read_text() == before
    assert "another server" in done.stdout
    assert "secret" not in done.stdout + done.stderr


@pytest.mark.parametrize("action", ["--install", "--mcp"])
def test_without_the_mcp_extra_it_says_what_to_install(home, settings, mcp, action):
    (mcp / "py2mcp.py").write_text('raise ImportError("no py2mcp here")')
    done = _run(home, action, modules=mcp)
    assert done.returncode == 1
    assert "aw_agents[mcp]" in done.stdout + done.stderr
    assert not settings.exists()


def test_install_does_not_touch_settings_it_cannot_read(home, settings, mcp):
    settings.write_text("{ not json")
    done = _run(home, "--install", modules=mcp)
    assert done.returncode == 1 and '"mcpServers"' in done.stdout
    assert settings.read_text() == "{ not json"


@pytest.mark.parametrize("others", [("--mcp",), ("--api",), ("--mcp", "--api")])
def test_install_goes_alone(home, settings, others):
    assert _run(home, "--install", *others).returncode != 0
    assert not settings.exists()
