"""scripts/deploy.py writes a server script for each platform."""

import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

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


def test_the_mcp_script_runs_from_a_windows_folder(monkeypatch, tmp_path):
    from aw_agents.adapters.mcp import create_mcp_server_script
    from aw_agents.agents.download import DownloadAgent

    path = tmp_path / "serve.py"
    monkeypatch.setattr(
        type(path), "absolute", lambda self: PureWindowsPath(r"C:\Users\me\serve.py")
    )
    create_mcp_server_script(DownloadAgent, "download", path)
    script = path.read_text(encoding="utf-8")
    assert '"args": ["C:/Users/me/serve.py"]' in script
    compile(script, "serve.py", "exec")


def test_an_unknown_agent_is_an_error(tmp_path):
    done = _deploy("mcp", "NoSuchAgent", "--output", tmp_path / "serve.py")
    assert done.returncode == 1 and "NoSuchAgent" in done.stdout
    assert list(tmp_path.iterdir()) == []
