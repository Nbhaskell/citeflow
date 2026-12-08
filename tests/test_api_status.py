from fastapi.testclient import TestClient

from citeflow import __version__
from citeflow.api.app import HOST, PORT, create_app
from citeflow.config import Settings


def client(**env: str) -> TestClient:
    settings = Settings(_env_file=None, **env)  # type: ignore[arg-type]
    return TestClient(create_app(settings))


def test_status_reports_settings_and_unbuilt_parts_as_null() -> None:
    response = client(CITEFLOW_PROVIDER="fake").get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "service": "citeflow",
        "version": __version__,
        "provider": "fake",
        "model": None,
        "allow_hosted": False,
        "synthetic_data": True,
        "model_reachable": None,
        "database": None,
        "mcp_server": None,
        "spend_usd_today": None,
    }


def test_status_names_the_local_model() -> None:
    body = client().get("/api/status").json()
    assert body["provider"] == "ollama"
    assert body["model"] == "qwen3:8b"


def test_api_binds_to_localhost_on_the_documented_port() -> None:
    assert HOST == "127.0.0.1"
    assert PORT == 8400


def test_status_is_in_the_openapi_schema() -> None:
    schema = client().get("/openapi.json").json()
    assert "/api/status" in schema["paths"]
