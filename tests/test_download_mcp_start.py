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


def _run(home, *args, text="", modules="", encoding="utf-8"):
    """Run the agent with a home of its own; `modules` is a folder to import from first."""
    homes = ("HOME", "APPDATA", "USERPROFILE", "XDG_CONFIG_HOME")
    env = os.environ | {k: str(home) for k in homes}
    path = os.pathsep.join(filter(None, [str(modules), env.get("PYTHONPATH")]))
    # unbuffered: a stray word on standard output is seen even if the server is stopped
    env |= {"PYTHONPATH": path, "PYTHONUNBUFFERED": "1"}
    return subprocess.run(
        [sys.executable, "-m", MODULE, *args],
        input=text,
        env=env | {"PYTHONIOENCODING": encoding},
        capture_output=True,
        encoding=encoding,
        timeout=60,
    )


def _servers(settings):
    return json.loads(settings.read_text(encoding="utf-8"))["mcpServers"]


STAND_IN = """
import json

class Server:
    def run(self):
        print(json.dumps({"id": json.loads(input())["id"]}))

def mk_mcp_server(*args, **kwargs):
    return Server()
"""


@pytest.fixture
def mcp(tmp_path):
    """A folder with a stand-in for py2mcp, and none of the `api` extra: a small install."""
    folder = tmp_path / "modules"
    folder.mkdir()
    (folder / "py2mcp.py").write_text(STAND_IN)
    (folder / "fastapi.py").write_text('raise ImportError("no fastapi here")')
    return folder


@pytest.fixture(params=["stand-in", "py2mcp"])
def any_mcp(request, mcp):
    """The stand-in, and py2mcp itself where it is installed."""
    if request.param == "stand-in":
        return mcp
    pytest.importorskip("py2mcp")
    return ""


@pytest.mark.parametrize("args", [(), ("--mcp",)])
def test_the_server_leaves_the_settings_alone_and_speaks_only_the_protocol(
    home, settings, any_mcp, args
):
    mine = '{"mcpServers": {"download": {"command": "/my/python", "args": ["x.py"]}}}'
    settings.write_text(mine)
    done = _run(home, *args, text=json.dumps(HELLO) + "\n", modules=any_mcp)
    assert settings.read_text() == mine
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert [a["id"] for a in answers] == [1], done.stderr


def test_the_server_makes_no_settings(home, settings, any_mcp):
    done = _run(home, "--mcp", text=json.dumps(HELLO) + "\n", modules=any_mcp)
    assert done.stdout and not settings.exists()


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
        {"command": "npx", "args": ["server-filesystem", "/home/me/aw_agents_data"]},
        {"command": "npx", "args": ["mcp-remote", "https://x.org/aw_agents"]},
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
    assert "did not write" in done.stdout
    assert "secret" not in done.stdout + done.stderr


@pytest.mark.parametrize(
    "started_with",
    [
        ["-m", "aw_agents.agents.download.agent", "--mcp"],
        [r"C:\old\aw_agents\agents\download\agent.py"],
        ["/x/aw_agents/agents/../agents/download/agent.py"],
    ],
)
def test_install_knows_its_own_entry(home, settings, mcp, started_with):
    entry = {"command": "python", "args": started_with}
    settings.write_text(json.dumps({"mcpServers": {"download": entry}}))
    assert _run(home, "--install", modules=mcp).returncode == 0
    assert _servers(settings)["download"]["command"] == sys.executable


@pytest.mark.parametrize("action", ["--install", "--mcp"])
def test_without_the_mcp_extra_it_says_what_to_install(home, settings, mcp, action):
    (mcp / "py2mcp.py").write_text('raise ImportError("no py2mcp here")')
    done = _run(home, action, modules=mcp, encoding="cp1252")  # which has no "❌"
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
