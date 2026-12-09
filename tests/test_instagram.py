from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from PIL import Image
from sqlalchemy.orm import Session

from app.models.admin import Admin
from app.models.instagram import InstagramAccount, InstagramPublication
from app.models.post import Post
from app.routers import instagram as instagram_router
from app.schemas.instagram import InstagramPublishRequest
from app.services import instagram as instagram_service
from app.services.story_card import HEIGHT, WIDTH, render_story_card


def _make_admin() -> Admin:
    admin = MagicMock(spec=Admin)
    admin.username = "admin"
    return admin


@pytest.fixture()
def ig_config(monkeypatch) -> SimpleNamespace:
    cfg = SimpleNamespace(
        instagram_enabled=True,
        meta_app_id="app123",
        meta_app_secret="secret",
        ig_config_id="cfg123",
        ig_redirect_uri="https://api.test/instagram/callback",
        ig_api_version="v27.0",
        instagram_token_key="unit-test-key",
        site_public_url="https://site.test",
        api_public_url="https://api.test",
        ig_default_hashtags="#Postais #Parnaiba",
        cloudinary_enabled=True,
        secret_key="state-secret",
        algorithm="HS256",
    )
    monkeypatch.setattr(instagram_service, "settings", cfg)
    monkeypatch.setattr(instagram_router, "settings", cfg)
    return cfg


def _make_post(db: Session, **overrides) -> Post:
    data = {
        "titulo": "A Parnaiba antiga",
        "slug": "a-parnaiba-antiga",
        "autor": "Redacao",
        "categoria": "cronica",
        "conteudo": "Texto",
        "status": "published",
        "imagem_capa_url": "https://cdn.test/cover.jpg",
    }
    data.update(overrides)
    post = Post(**data)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


def _connect_account(db: Session) -> InstagramAccount:
    account = InstagramAccount(
        ig_user_id="ig1",
        username="postais",
        page_id="page1",
        access_token=instagram_service.encrypt_token("page-token"),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


# --- Config / OAuth ----------------------------------------------------------


def test_login_url_includes_unified_login_params(ig_config):
    url = instagram_service.build_login_url("state-abc")

    assert url.startswith("https://www.facebook.com/v27.0/dialog/oauth?")
    assert "client_id=app123" in url
    assert "config_id=cfg123" in url
    assert "redirect_uri=https%3A%2F%2Fapi.test%2Finstagram%2Fcallback" in url
    assert "state=state-abc" in url
    assert "response_type=code" in url


def test_login_url_falls_back_to_scopes_without_config_id(ig_config, monkeypatch):
    ig_config.ig_config_id = ""
    url = instagram_service.build_login_url("s")
    assert "scope=instagram_basic" in url


def test_instagram_disabled_raises_503(ig_config):
    ig_config.instagram_enabled = False
    with pytest.raises(HTTPException) as exc:
        instagram_service.ensure_enabled()
    assert exc.value.status_code == 503


def test_token_encryption_roundtrip(ig_config):
    encrypted = instagram_service.encrypt_token("super-secret-token")
    assert encrypted != "super-secret-token"
    assert instagram_service.decrypt_token(encrypted) == "super-secret-token"


def test_decrypt_invalid_token_raises(ig_config):
    with pytest.raises(HTTPException):
        instagram_service.decrypt_token("not-a-fernet-token")


# --- Story card --------------------------------------------------------------


def test_story_card_is_1080x1920_jpeg():
    data = render_story_card(
        "A Parnaíba antiga e as memórias do rio",
        subtitle="Crônica de um tempo que não volta",
        footer="https://site.test",
    )

    assert len(data) < 8 * 1024 * 1024
    image = Image.open(BytesIO(data))
    assert image.format == "JPEG"
    assert image.size == (WIDTH, HEIGHT)


# --- Caption / URLs ----------------------------------------------------------


def test_build_feed_caption_has_title_link_and_hashtags(ig_config):
    post = Post(
        titulo="Titulo",
        slug="meu-post",
        autor="A",
        categoria="cronica",
        conteudo="x",
        subtitulo="Resumo curto",
    )
    caption = instagram_service.build_feed_caption(post)

    assert "Titulo" in caption
    assert "Resumo curto" in caption
    assert "https://site.test/pages/post.html?slug=meu-post" in caption
    assert "#Parnaiba" in caption


def test_absolute_media_url_uses_api_for_static(ig_config):
    assert (
        instagram_service.absolute_media_url("/static/uploads/a.jpg")
        == "https://api.test/static/uploads/a.jpg"
    )
    assert (
        instagram_service.absolute_media_url("https://cdn.test/a.jpg")
        == "https://cdn.test/a.jpg"
    )


# --- Publish -----------------------------------------------------------------


def _install_fake_graph(monkeypatch, *, fail_on_media: bool = False) -> list[dict]:
    calls: list[dict] = []

    def fake_request(method, url, *, access_token=None, params=None, data=None):
        calls.append(
            {
                "method": method,
                "url": url,
                "access_token": access_token,
                "params": params,
                "data": data,
            }
        )
        if fail_on_media and url.rstrip("/").endswith("/media"):
            raise HTTPException(status_code=502, detail="Instagram: falha")
        if url.endswith("/oauth/access_token"):
            if params and params.get("grant_type") == "fb_exchange_token":
                return {"access_token": "long-token", "expires_in": 3600}
            return {"access_token": "short-token", "expires_in": 3600}
        if url.endswith("/media_publish"):
            return {"id": "media1"}
        if url.rstrip("/").endswith("/media"):
            return {"id": "container1"}
        if url.rstrip("/").endswith("/container1"):
            return {"status_code": "FINISHED"}
        if url.endswith("/me/accounts"):
            return {
                "data": [
                    {
                        "id": "page1",
                        "name": "Page",
                        "access_token": "page-token",
                        "instagram_business_account": {
                            "id": "ig1",
                            "username": "postais",
                        },
                    }
                ]
            }
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(instagram_service, "_request", fake_request)
    return calls


def test_publish_feed_success(ig_config, db_session: Session, monkeypatch):
    post = _make_post(db_session)
    _connect_account(db_session)
    calls = _install_fake_graph(monkeypatch)

    publication = instagram_router.instagram_publish(
        post.id,
        InstagramPublishRequest(media_type="feed"),
        _make_admin(),
        db_session,
    )

    assert publication.status == "published"
    assert publication.media_id == "media1"
    assert publication.container_id == "container1"
    media_call = next(c for c in calls if c["method"] == "POST" and c["data"])
    assert media_call["data"]["image_url"] == "https://cdn.test/cover.jpg"
    assert "Leia no site" in media_call["data"]["caption"]


def test_publish_story_uploads_card_and_uses_stories_type(
    ig_config, db_session: Session, monkeypatch
):
    post = _make_post(db_session)
    _connect_account(db_session)
    calls = _install_fake_graph(monkeypatch)
    monkeypatch.setattr(
        instagram_router,
        "store_image",
        lambda db, filename, content: "https://cdn.test/story.jpg",
    )

    publication = instagram_router.instagram_publish(
        post.id,
        InstagramPublishRequest(media_type="story"),
        _make_admin(),
        db_session,
    )

    assert publication.status == "published"
    story_call = next(c for c in calls if c["data"] and "image_url" in c["data"])
    assert story_call["data"]["media_type"] == "STORIES"
    assert "caption" not in story_call["data"]


def test_publish_requires_published_post(ig_config, db_session: Session, monkeypatch):
    post = _make_post(db_session, status="draft")
    _connect_account(db_session)
    _install_fake_graph(monkeypatch)

    with pytest.raises(HTTPException) as exc:
        instagram_router.instagram_publish(
            post.id, InstagramPublishRequest(), _make_admin(), db_session
        )
    assert exc.value.status_code == 400


def test_publish_requires_connected_account(ig_config, db_session: Session):
    post = _make_post(db_session)

    with pytest.raises(HTTPException) as exc:
        instagram_router.instagram_publish(
            post.id, InstagramPublishRequest(), _make_admin(), db_session
        )
    assert exc.value.status_code == 409


def test_story_requires_cloudinary(ig_config, db_session: Session, monkeypatch):
    ig_config.cloudinary_enabled = False
    post = _make_post(db_session)
    _connect_account(db_session)

    with pytest.raises(HTTPException) as exc:
        instagram_router.instagram_publish(
            post.id,
            InstagramPublishRequest(media_type="story"),
            _make_admin(),
            db_session,
        )
    assert exc.value.status_code == 400
    assert "Cloudinary" in exc.value.detail


def test_failed_publish_is_recorded(ig_config, db_session: Session, monkeypatch):
    post = _make_post(db_session)
    _connect_account(db_session)
    _install_fake_graph(monkeypatch, fail_on_media=True)

    with pytest.raises(HTTPException):
        instagram_router.instagram_publish(
            post.id, InstagramPublishRequest(), _make_admin(), db_session
        )

    publication = db_session.query(InstagramPublication).one()
    assert publication.status == "failed"
    assert publication.erro and "Instagram" in publication.erro


# --- Status / callback / disconnect -----------------------------------------


def test_status_reflects_connection(ig_config, db_session: Session):
    before = instagram_router.instagram_status(_make_admin(), db_session)
    assert before.configured is True
    assert before.connected is False

    _connect_account(db_session)
    after = instagram_router.instagram_status(_make_admin(), db_session)
    assert after.connected is True
    assert after.username == "postais"
    assert after.ig_user_id == "ig1"


def test_callback_rejects_invalid_state(ig_config, db_session: Session):
    response = instagram_router.instagram_callback(
        db_session, code="abc", state="garbage"
    )
    assert response.status_code == 307
    assert response.headers["location"] == "https://site.test/admin/?instagram=error"


def test_callback_saves_account(ig_config, db_session: Session, monkeypatch):
    _install_fake_graph(monkeypatch)
    state = instagram_router._create_state(_make_admin())

    response = instagram_router.instagram_callback(db_session, code="abc", state=state)

    assert (
        response.headers["location"] == "https://site.test/admin/?instagram=connected"
    )
    account = db_session.query(InstagramAccount).one()
    assert account.ig_user_id == "ig1"
    assert account.username == "postais"
    assert instagram_service.decrypt_token(account.access_token) == "page-token"


def test_publishing_limit(ig_config, db_session: Session, monkeypatch):
    _connect_account(db_session)

    def fake_request(method, url, *, access_token=None, params=None, data=None):
        return {"data": [{"quota_usage": 3, "config": {"quota_total": 25}}]}

    monkeypatch.setattr(instagram_service, "_request", fake_request)

    limit = instagram_router.instagram_publishing_limit(_make_admin(), db_session)
    assert limit.quota_usage == 3
    assert limit.config == {"quota_total": 25}


def test_disconnect_removes_account(ig_config, db_session: Session):
    _connect_account(db_session)
    instagram_router.instagram_disconnect(_make_admin(), db_session)
    assert db_session.query(InstagramAccount).count() == 0
