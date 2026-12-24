"""scripts/deploy.py writes a server script for each platform."""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from aw_agents.adapters import create_api_server_script, create_mcp_server_script
from aw_agents.agents.download import DownloadAgent

ROOT = Path(__file__).parent.parent


def _deploy(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "deploy.py"), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
    )


@pytest.mark.parametrize(
    "kind, options, expected",
    [
        ("mcp", [], ['MCPAdapter(agent, "download")']),
        ("mcp", ["--server-name", "mine"], ['MCPAdapter(agent, "mine")']),
        ("api", ["--port", "8011"], ["OpenAPIAdapter(agent)", "default=8011"]),
    ],
)
def test_a_script_is_written(tmp_path, kind, options, expected):
    path = tmp_path / "serve.py"
    done = _deploy(kind, "DownloadAgent", "--output", path, *options)
    assert done.returncode == 0, done.stderr
    script = path.read_text(encoding="utf-8")
    compile(script, str(path), "exec")
    assert "import DownloadAgent" in script
    assert all(text in script for text in expected)


@pytest.mark.parametrize("name", ["download", 'my "own"'])
@pytest.mark.parametrize(
    "path", [r"C:\Users\me\serve.py", r"\\host\new\é.py", '/a/quo"te.py', '/a/"""/x.py']
)
def test_the_mcp_script_runs_whatever_its_path_and_name(
    monkeypatch, tmp_path, path, name
):
    script = tmp_path / "serve.py"
    with monkeypatch.context() as patch:
        patch.setattr(type(script), "absolute", lambda self: path)
        create_mcp_server_script(DownloadAgent, name, script)
    text = script.read_text(encoding="utf-8")
    compile(text, "serve.py", "exec")
    settings = ast.get_docstring(ast.parse(text)).partition("your config:")[2]
    entry = {"command": "python", "args": [path]}
    assert json.loads(settings) == {"mcpServers": {name: entry}}
    assert f"MCPAdapter(agent, {json.dumps(name)})" in text


@pytest.mark.skipif(sys.platform == "win32", reason="a name cannot hold a backslash")
def test_the_api_script_runs_with_a_backslash_in_its_name(tmp_path):
    script = create_api_server_script(DownloadAgent, tmp_path / r"back\Users.py")
    compile(script.read_text(encoding="utf-8"), "serve.py", "exec")


def test_an_unknown_agent_is_an_error(tmp_path):
    done = _deploy("mcp", "NoSuchAgent", "--output", tmp_path / "serve.py")
    assert done.returncode == 1 and "NoSuchAgent" in done.stdout
    assert list(tmp_path.iterdir()) == []
