"""Instagram (Meta Graph API) publishing helpers.

Uses the Unified Login / Facebook Login for Business flow. All network calls go
through :func:`_request` so tests can stub a single seam.
"""

import base64
import hashlib
import logging
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.instagram import InstagramAccount
from app.models.post import Post

logger = logging.getLogger(__name__)

GRAPH_HOST = "https://graph.facebook.com"
OAUTH_DIALOG = "https://www.facebook.com/{version}/dialog/oauth"
OAUTH_TOKEN = "https://graph.facebook.com/{version}/oauth/access_token"

LOGIN_SCOPES = "instagram_basic,instagram_content_publish,pages_show_list"

CONTAINER_POLL_ATTEMPTS = 5
CONTAINER_POLL_DELAY = 1.0


# --- Configuration -----------------------------------------------------------


def ensure_enabled() -> None:
    if not settings.instagram_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Integracao com o Instagram nao configurada no servidor",
        )


def build_login_url(state: str) -> str:
    """Return the Meta OAuth dialog URL the admin is redirected to."""
    ensure_enabled()
    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": settings.ig_redirect_uri,
        "state": state,
        "response_type": "code",
    }
    if settings.ig_config_id:
        # Facebook Login for Business: the configuration owns the scopes.
        params["config_id"] = settings.ig_config_id
    else:
        params["scope"] = LOGIN_SCOPES
    return f"{OAUTH_DIALOG.format(version=settings.ig_api_version)}?{urlencode(params)}"


# --- Token encryption --------------------------------------------------------


def _fernet() -> Fernet:
    seed = settings.instagram_token_key or settings.secret_key
    if not seed:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Chave de criptografia do Instagram ausente",
        )
    key = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode("utf-8")).decode("utf-8")


def decrypt_token(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        logger.error("Could not decrypt the stored Instagram token")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Nao foi possivel ler o token do Instagram; reconecte a conta",
        ) from None


# --- HTTP plumbing -----------------------------------------------------------


def _error_detail(response: httpx.Response) -> str:
    try:
        error = response.json().get("error", {})
    except ValueError:
        return f"HTTP {response.status_code}"
    return (
        error.get("error_user_msg")
        or error.get("message")
        or f"HTTP {response.status_code}"
    )


def _request(
    method: str,
    url: str,
    *,
    access_token: str | None = None,
    params: dict | None = None,
    data: dict | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}
    try:
        response = httpx.request(
            method,
            url,
            params=params,
            data=data,
            headers=headers,
            timeout=30.0,
        )
    except httpx.HTTPError:
        logger.exception("Instagram request failed: %s %s", method, url)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Falha de comunicacao com a API do Instagram",
        ) from None

    if response.status_code >= 400:
        detail = _error_detail(response)
        logger.warning("Instagram API error (%s): %s", response.status_code, detail)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Instagram: {detail}",
        )

    try:
        return response.json()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Resposta invalida da API do Instagram",
        ) from None


def _graph_url(path: str) -> str:
    return f"{GRAPH_HOST}/{settings.ig_api_version}{path}"


def _graph_get(path: str, access_token: str, params: dict | None = None) -> dict:
    return _request("GET", _graph_url(path), access_token=access_token, params=params)


def _graph_post(path: str, access_token: str, data: dict) -> dict:
    return _request("POST", _graph_url(path), access_token=access_token, data=data)


# --- OAuth -------------------------------------------------------------------


def exchange_code(code: str) -> dict:
    """Exchange the OAuth code for a long-lived token.

    Falls back to the short-lived token when the long-lived exchange is not
    supported (e.g. a Business Integration System User token).
    """
    ensure_enabled()
    token_url = OAUTH_TOKEN.format(version=settings.ig_api_version)
    short = _request(
        "GET",
        token_url,
        params={
            "client_id": settings.meta_app_id,
            "client_secret": settings.meta_app_secret,
            "redirect_uri": settings.ig_redirect_uri,
            "code": code,
        },
    )
    if "access_token" not in short:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="O Instagram nao retornou um token de acesso",
        )

    try:
        long_lived = _request(
            "GET",
            token_url,
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": short["access_token"],
            },
        )
    except HTTPException:
        long_lived = short

    return {
        "access_token": long_lived.get("access_token", short["access_token"]),
        "expires_in": long_lived.get("expires_in", short.get("expires_in")),
    }


def fetch_instagram_accounts(user_token: str) -> list[dict]:
    """Return the Instagram professional accounts linked to the user's Pages."""
    data = _graph_get(
        "/me/accounts",
        user_token,
        params={
            "fields": "id,name,instagram_business_account{id,username},access_token",
            "limit": 100,
        },
    )
    accounts: list[dict] = []
    for page in data.get("data", []):
        instagram = page.get("instagram_business_account") or {}
        if not instagram.get("id"):
            continue
        accounts.append(
            {
                "ig_user_id": instagram["id"],
                "username": instagram.get("username"),
                "page_id": page.get("id"),
                "page_name": page.get("name"),
                "page_access_token": page.get("access_token"),
            }
        )
    return accounts


def save_accounts(
    db: Session, accounts: list[dict], token_data: dict
) -> list[InstagramAccount]:
    expires_in = token_data.get("expires_in")
    expires_at = None
    if expires_in:
        expires_at = datetime.now(UTC) + timedelta(seconds=int(expires_in))

    saved: list[InstagramAccount] = []
    for account in accounts:
        token = account.get("page_access_token") or token_data["access_token"]
        row = (
            db.query(InstagramAccount)
            .filter(InstagramAccount.ig_user_id == account["ig_user_id"])
            .first()
        )
        if row is None:
            row = InstagramAccount(ig_user_id=account["ig_user_id"])
            db.add(row)
        row.username = account.get("username")
        row.page_id = account.get("page_id")
        row.access_token = encrypt_token(token)
        row.token_expires_at = expires_at
        saved.append(row)

    db.commit()
    for row in saved:
        db.refresh(row)
    return saved


# --- Publishing --------------------------------------------------------------


def absolute_media_url(url: str) -> str:
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("/static"):
        base = settings.api_public_url
    else:
        base = settings.site_public_url
    return f"{base.rstrip('/')}/{url.lstrip('/')}"


def build_feed_caption(post: Post) -> str:
    lines = [post.titulo.strip()]
    summary = (post.subtitulo or post.resumo or "").strip()
    if summary:
        if len(summary) > 280:
            summary = summary[:277].rstrip() + "..."
        lines.extend(["", summary])

    if post.slug:
        link = (
            f"{settings.site_public_url.rstrip('/')}/pages/post.html"
            f"?slug={quote(post.slug)}"
        )
        lines.extend(["", f"Leia no site: {link}"])

    hashtags = settings.ig_default_hashtags.strip()
    if hashtags:
        lines.extend(["", hashtags])

    return "\n".join(lines).strip()[:2200]


def create_image_container(
    ig_user_id: str,
    access_token: str,
    image_url: str,
    *,
    caption: str | None = None,
    media_type: str | None = None,
) -> str:
    data = {"image_url": image_url}
    if caption:
        data["caption"] = caption
    if media_type:
        data["media_type"] = media_type
    result = _graph_post(f"/{ig_user_id}/media", access_token, data)
    return result["id"]


def wait_for_container(
    container_id: str,
    access_token: str,
    attempts: int | None = None,
    delay: float | None = None,
) -> None:
    """Poll the container until Meta reports it is ready to publish."""
    attempts = attempts or CONTAINER_POLL_ATTEMPTS
    delay = CONTAINER_POLL_DELAY if delay is None else delay

    for remaining in range(attempts, 0, -1):
        data = _graph_get(
            f"/{container_id}", access_token, params={"fields": "status_code"}
        )
        code = data.get("status_code")
        if code in (None, "FINISHED", "PUBLISHED"):
            return
        if code in ("ERROR", "EXPIRED"):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"O Instagram rejeitou a midia (status {code})",
            )
        if remaining > 1:
            time.sleep(delay)

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="O Instagram ainda esta processando a midia; tente novamente",
    )


def publish_container(ig_user_id: str, access_token: str, container_id: str) -> str:
    result = _graph_post(
        f"/{ig_user_id}/media_publish",
        access_token,
        {"creation_id": container_id},
    )
    return result["id"]


def get_publishing_limit(ig_user_id: str, access_token: str) -> dict:
    data = _graph_get(
        f"/{ig_user_id}/content_publishing_limit",
        access_token,
        params={"fields": "quota_usage,config"},
    )
    items = data.get("data") or []
    return items[0] if items else {}
