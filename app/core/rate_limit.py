from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


def get_client_ip(request: Request) -> str:
    header = settings.client_ip_header
    forwarded = request.headers.get(header, "").strip() if header else ""
    return forwarded or get_remote_address(request)


limiter = Limiter(key_func=get_client_ip)
