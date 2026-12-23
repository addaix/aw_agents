"""Who can call the HTTP server, and what it lets them do."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from aw_agents.adapters import openapi
from aw_agents.adapters.openapi import OpenAPIAdapter, create_api_server_script
from aw_agents.agents.download import DownloadAgent
from aw_agents.base import AgentBase, create_json_schema

KEY = "an-invented-key"


class Recorder(AgentBase):
    """An agent that notes its calls."""

    def __init__(self):
        self.calls = []

    def get_tools(self):
        schema = create_json_schema({"text": {"type": "string"}}, required=["text"])
        return [
            {"name": name, "description": "Note.", "parameters": schema}
            for name in ("take_note", "take_another")
        ]

    def execute_tool(self, name, arguments):
        self.calls.append(arguments)
        return {"success": True, "data": None}


@pytest.fixture(autouse=True)
def no_key_in_the_environment(monkeypatch):
    monkeypatch.delenv("AW_AGENTS_API_KEY", raising=False)


def _post(adapter, headers=None, path="/take-note"):
    return TestClient(adapter.app).post(path, json={"text": "x"}, headers=headers or {})


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer another-key"},
        {"Authorization": f"Bearer {KEY}x"},
        {"Authorization": f"Bearer {KEY[:-1]}"},
        {"Authorization": f"Basic {KEY}"},
        {"Authorization": KEY},
        {"Authorization": "Bearer cl\u00e9".encode()},
    ],
)
def test_a_call_without_the_key_is_refused(headers):
    agent = Recorder()
    adapter = OpenAPIAdapter(agent, api_key=KEY)
    for path in ("/take-note", "/take-another"):
        response = _post(adapter, headers, path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert KEY not in response.text
    assert agent.calls == []


def test_a_call_with_the_key_is_let_in():
    response = _post(
        OpenAPIAdapter(Recorder(), api_key=KEY), {"Authorization": f"Bearer {KEY}"}
    )
    assert response.status_code != 401


def test_the_key_comes_from_the_argument_then_the_environment(monkeypatch):
    monkeypatch.setenv("AW_AGENTS_API_KEY", "from-the-environment")
    assert OpenAPIAdapter(Recorder()).api_key == "from-the-environment"
    assert OpenAPIAdapter(Recorder(), api_key=KEY).api_key == KEY
    assert OpenAPIAdapter(Recorder(), api_key=" ").api_key == "from-the-environment"


def test_a_key_is_what_a_header_can_carry():
    assert OpenAPIAdapter(Recorder(), api_key=f" {KEY}\n").api_key == KEY
    for key in ("cl\u00e9", "two words", "a\nb"):
        with pytest.raises(ValueError) as error:
            OpenAPIAdapter(Recorder(), api_key=key)
        assert key not in str(error.value)


def test_the_key_does_not_change_once_the_server_is_made():
    with pytest.raises(AttributeError):
        OpenAPIAdapter(Recorder(), api_key=KEY).api_key = ""


@pytest.mark.parametrize("unset", [None, "", "  "])
def test_without_a_key_a_new_one_is_made(monkeypatch, unset):
    if unset is not None:
        monkeypatch.setenv("AW_AGENTS_API_KEY", unset)
    first, second = OpenAPIAdapter(Recorder()), OpenAPIAdapter(Recorder())
    assert len(first.api_key) >= 32 and first.api_key != second.api_key
    assert _post(first).status_code == 401


def test_run_listens_on_this_machine_and_shows_only_a_new_key(monkeypatch, capsys):
    runs = []
    monkeypatch.setattr(openapi.uvicorn, "run", lambda app, **kw: runs.append(kw))

    adapter = OpenAPIAdapter(Recorder())
    adapter.run()
    assert adapter.api_key in capsys.readouterr().out
    OpenAPIAdapter(Recorder(), api_key=KEY).run(host="0.0.0.0")
    assert KEY not in capsys.readouterr().out
    assert [r["host"] for r in runs] == ["127.0.0.1", "0.0.0.0"]


def test_web_pages_are_let_in_by_name():
    def allowed(origin, **kwargs):
        adapter = OpenAPIAdapter(Recorder(), api_key=KEY, **kwargs)
        response = TestClient(adapter.app).get("/health", headers={"Origin": origin})
        return response.headers.get("access-control-allow-origin")

    page = "https://page.example"
    assert allowed(page) is None
    assert allowed(page, cors_origins=[page]) == page
    assert allowed(page, cors_origins=page) == page
    assert allowed("https://other.example", cors_origins=[page]) is None


def test_a_named_page_can_send_the_key():
    page = "https://page.example"
    adapter = OpenAPIAdapter(Recorder(), api_key=KEY, cors_origins=[page])
    response = TestClient(adapter.app).options(
        "/take-note",
        headers={
            "Origin": page,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in response.headers


@pytest.mark.parametrize(
    "arguments, host", [([], "127.0.0.1"), (["--host", "::"], "::")]
)
def test_the_download_command_takes_a_host(monkeypatch, arguments, host):
    from aw_agents.agents.download import agent

    runs = []
    monkeypatch.setattr(openapi.uvicorn, "run", lambda app, **kw: runs.append(kw))
    monkeypatch.setattr("sys.argv", ["agent", "--api", *arguments])
    agent.main()
    assert runs == [{"host": host, "port": 8000}]


def test_the_served_download_agent_keeps_to_its_folder(tmp_path):
    adapter = OpenAPIAdapter(DownloadAgent(default_download_dir=tmp_path / "in"))
    result = adapter.agent.execute_tool(
        "list_downloads", {"download_dir": str(tmp_path)}
    )
    assert not result["success"] and "outside" in result["message"]


def test_the_generated_script_listens_on_this_machine(tmp_path):
    script = create_api_server_script(DownloadAgent, tmp_path / "serve.py").read_text()
    compile(script, "serve.py", "exec")
    assert "127.0.0.1" in script and "0.0.0.0" not in script
    assert "AW_AGENTS_API_KEY" in script
    assert "host=args.host" in script


@pytest.mark.parametrize(
    "host, shown", [("0.0.0.0", "localhost"), ("::", "localhost"), ("::1", "[::1]")]
)
def test_the_address_in_the_schema(monkeypatch, host, shown):
    adapter = OpenAPIAdapter(Recorder(), api_key=KEY)
    monkeypatch.setattr("fastapi.openapi.utils.get_openapi", lambda **_: {"info": {}})
    schema = adapter._customize_openapi_schema(host, 8000)
    assert schema["servers"][0]["url"] == f"http://{shown}:8000"
