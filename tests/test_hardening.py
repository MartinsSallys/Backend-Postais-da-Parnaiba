import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.testclient import TestClient

from app import main
from app.core.security import DUMMY_PASSWORD_HASH
from app.routers import auth
from app.schemas.auth import LoginRequest
from app.schemas.post import PostCreate, PostUpdate
from app.schemas.postal import PostalCreate
from app.schemas.timeline_event import (
    TimelineEventCreate,
    TimelineEventResponse,
    TimelineEventUpdate,
)


def _client(monkeypatch, *, debug: bool, environment: str) -> TestClient:
    monkeypatch.setattr(main.settings, "debug", debug)
    monkeypatch.setattr(main.settings, "environment", environment)
    return TestClient(main.create_app(run_startup_tasks=False))


def test_production_hides_api_schema_and_sends_security_headers(monkeypatch):
    client = _client(monkeypatch, debug=False, environment="production")

    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path).status_code == 404

    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["content-security-policy"] == main.API_CSP
    assert headers["strict-transport-security"] == main.HSTS
    assert client.get("/nao-existe").headers["x-content-type-options"] == "nosniff"


def test_debug_keeps_docs_usable(monkeypatch):
    client = _client(monkeypatch, debug=True, environment="development")

    assert client.get("/openapi.json").status_code == 200
    headers = client.get("/docs").headers
    assert "content-security-policy" not in headers
    assert "strict-transport-security" not in headers
    assert headers["x-content-type-options"] == "nosniff"


def test_login_with_unknown_user_still_runs_password_check(
    db_session: Session, monkeypatch
):
    checked = []

    def fake_verify(password: str, hashed: str) -> bool:
        checked.append(hashed)
        return True

    monkeypatch.setattr(auth, "verify_password", fake_verify)
    request = Request(scope={"type": "http", "method": "POST", "path": "/auth/login"})

    with pytest.raises(auth.HTTPException) as exc_info:
        auth.login(request, LoginRequest(username="ninguem", password="x"), db_session)

    assert exc_info.value.status_code == 401
    assert checked == [DUMMY_PASSWORD_HASH]


@pytest.mark.parametrize(
    ("schema", "payload"),
    [
        (
            PostCreate,
            {
                "titulo": "x" * 221,
                "autor": "a",
                "categoria": "cronica",
                "conteudo": "c",
            },
        ),
        (PostUpdate, {"resumo": "x" * 501}),
        (PostalCreate, {"titulo": "x" * 181, "descricao": "d", "epoca": "1940"}),
        (
            TimelineEventCreate,
            {"titulo": "t", "data_evento": "x" * 51, "descricao": "d"},
        ),
        (LoginRequest, {"username": "x" * 81, "password": "p"}),
    ],
)
def test_oversized_fields_are_rejected(schema, payload):
    with pytest.raises(ValidationError):
        schema(**payload)


@pytest.mark.parametrize(
    "link", ["javascript:alert(1)", "JavaScript:alert(1)", "data:x"]
)
def test_timeline_link_must_be_http(link):
    with pytest.raises(ValidationError):
        TimelineEventCreate(
            titulo="t", data_evento="1900", descricao="d", link_externo=link
        )
    with pytest.raises(ValidationError):
        TimelineEventUpdate(link_externo=link)


def test_timeline_accepts_http_links_and_empty_values():
    base = {"titulo": "t", "data_evento": "1900", "descricao": "d"}
    assert TimelineEventCreate(**base, link_externo="https://exemplo.com").link_externo
    assert TimelineEventCreate(**base, link_externo=None).link_externo is None
    assert TimelineEventUpdate(link_externo="").link_externo == ""


def test_stored_events_with_old_links_can_still_be_read():
    event = TimelineEventResponse(
        id=1,
        titulo="t",
        data_evento="1900",
        descricao="d",
        link_externo="ftp://antigo",
        criado_em="2026-01-01T00:00:00Z",
    )
    assert event.link_externo == "ftp://antigo"
