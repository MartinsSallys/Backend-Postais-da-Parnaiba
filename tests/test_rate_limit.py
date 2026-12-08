from starlette.requests import Request

from app.core import rate_limit
from app.core.rate_limit import get_client_ip


def _request(headers: dict[str, str]) -> Request:
    return Request(
        scope={
            "type": "http",
            "method": "POST",
            "path": "/auth/login",
            "client": ("10.0.0.1", 1234),
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        }
    )


def test_forged_x_forwarded_for_does_not_change_the_key(monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "client_ip_header", "")
    assert get_client_ip(_request({"X-Forwarded-For": "203.0.113.7"})) == "10.0.0.1"


def test_trusted_header_is_used_when_configured(monkeypatch):
    monkeypatch.setattr(rate_limit.settings, "client_ip_header", "CF-Connecting-IP")
    request = _request(
        {"CF-Connecting-IP": "198.51.100.4", "X-Forwarded-For": "203.0.113.7"}
    )
    assert get_client_ip(request) == "198.51.100.4"
    assert get_client_ip(_request({})) == "10.0.0.1"
