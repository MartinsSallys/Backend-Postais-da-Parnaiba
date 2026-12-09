import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.models.admin import Admin
from app.models.instagram import (
    InstagramAccount,
    InstagramMediaType,
    InstagramPublication,
    InstagramPublicationStatus,
)
from app.models.post import ContentStatus, Post
from app.routers.deps import get_current_admin
from app.schemas.instagram import (
    InstagramLoginUrl,
    InstagramPublicationResponse,
    InstagramPublishingLimit,
    InstagramPublishRequest,
    InstagramStatus,
)
from app.services import instagram as ig
from app.services.media import store_image
from app.services.story_card import render_story_card

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/instagram", tags=["Instagram"])

STATE_SCOPE = "instagram-oauth"
STATE_TTL_MINUTES = 10


def _create_state(admin: Admin) -> str:
    payload = {
        "sub": admin.username,
        "scope": STATE_SCOPE,
        "exp": datetime.now(UTC) + timedelta(minutes=STATE_TTL_MINUTES),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def _verify_state(state: str) -> str | None:
    try:
        payload = jwt.decode(
            state, settings.secret_key, algorithms=[settings.algorithm]
        )
    except jwt.PyJWTError:
        return None
    if payload.get("scope") != STATE_SCOPE:
        return None
    subject = payload.get("sub")
    return subject if isinstance(subject, str) else None


def _connected_account(db: Session) -> InstagramAccount | None:
    return db.query(InstagramAccount).order_by(InstagramAccount.id).first()


def _admin_redirect(result: str) -> RedirectResponse:
    base = settings.site_public_url.rstrip("/")
    return RedirectResponse(f"{base}/admin/?instagram={result}")


@router.get("/status", response_model=InstagramStatus)
def instagram_status(
    _admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    account = _connected_account(db)
    return InstagramStatus(
        configured=settings.instagram_enabled,
        connected=account is not None,
        username=account.username if account else None,
        ig_user_id=account.ig_user_id if account else None,
        conectado_em=account.conectado_em if account else None,
        token_expires_at=account.token_expires_at if account else None,
    )


@router.get("/login-url", response_model=InstagramLoginUrl)
def instagram_login_url(
    admin: Annotated[Admin, Depends(get_current_admin)],
):
    return InstagramLoginUrl(url=ig.build_login_url(_create_state(admin)))


@router.get("/callback")
def instagram_callback(
    db: Annotated[Session, Depends(get_db)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
):
    """OAuth redirect target. Reached by the browser, so the signed state is
    what proves the admin started the flow (no bearer token is present)."""
    if error:
        logger.warning("Instagram OAuth denied: %s (%s)", error, error_description)
        return _admin_redirect("error")
    if not code or not state or _verify_state(state) is None:
        logger.warning("Instagram OAuth callback with invalid code/state")
        return _admin_redirect("error")

    try:
        token_data = ig.exchange_code(code)
        accounts = ig.fetch_instagram_accounts(token_data["access_token"])
        if not accounts:
            logger.warning("No Instagram professional account found for this login")
            return _admin_redirect("no_account")
        ig.save_accounts(db, accounts, token_data)
    except HTTPException:
        logger.exception("Instagram OAuth exchange failed")
        return _admin_redirect("error")

    return _admin_redirect("connected")


@router.get("/publishing-limit", response_model=InstagramPublishingLimit)
def instagram_publishing_limit(
    _admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    ig.ensure_enabled()
    account = _connected_account(db)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nenhuma conta do Instagram conectada",
        )
    limit = ig.get_publishing_limit(
        account.ig_user_id, ig.decrypt_token(account.access_token)
    )
    return InstagramPublishingLimit(
        quota_usage=limit.get("quota_usage"),
        config=limit.get("config"),
    )


@router.get("/publications", response_model=list[InstagramPublicationResponse])
def instagram_publications(
    post_id: Annotated[int, Query(ge=1)],
    _admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    return (
        db.query(InstagramPublication)
        .filter(InstagramPublication.post_id == post_id)
        .order_by(InstagramPublication.id.desc())
        .all()
    )


@router.post("/publish/{post_id}", response_model=InstagramPublicationResponse)
def instagram_publish(
    post_id: int,
    payload: InstagramPublishRequest,
    _admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    ig.ensure_enabled()

    account = _connected_account(db)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conecte uma conta do Instagram antes de publicar",
        )

    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Post nao encontrado"
        )
    if post.status != ContentStatus.published.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Apenas posts publicados podem ser enviados ao Instagram",
        )

    is_story = payload.media_type == InstagramMediaType.story
    if is_story:
        if not settings.cloudinary_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Publicar Stories exige o Cloudinary configurado: a API do "
                    "Instagram precisa de uma URL publica para buscar a imagem"
                ),
            )
    elif not post.imagem_capa_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O post precisa ter uma imagem de capa para o feed",
        )

    publication = InstagramPublication(
        post_id=post.id,
        media_type=payload.media_type.value,
        status=InstagramPublicationStatus.pending.value,
    )
    db.add(publication)
    db.commit()
    db.refresh(publication)

    access_token = ig.decrypt_token(account.access_token)

    try:
        if is_story:
            card = render_story_card(
                post.titulo,
                subtitle=post.subtitulo or post.resumo,
                footer=settings.site_public_url,
            )
            stored_url = store_image(db, f"story-{post.id}.jpg", card)
            container_id = ig.create_image_container(
                account.ig_user_id,
                access_token,
                ig.absolute_media_url(stored_url),
                media_type="STORIES",
            )
        else:
            container_id = ig.create_image_container(
                account.ig_user_id,
                access_token,
                ig.absolute_media_url(post.imagem_capa_url),
                caption=ig.build_feed_caption(post),
            )

        publication.container_id = container_id
        ig.wait_for_container(container_id, access_token)
        publication.media_id = ig.publish_container(
            account.ig_user_id, access_token, container_id
        )
        publication.status = InstagramPublicationStatus.published.value
        publication.erro = None
    except HTTPException as exc:
        publication.status = InstagramPublicationStatus.failed.value
        publication.erro = str(exc.detail)
        db.commit()
        db.refresh(publication)
        raise
    except Exception as exc:
        logger.exception("Unexpected error publishing post %s to Instagram", post_id)
        publication.status = InstagramPublicationStatus.failed.value
        publication.erro = "Erro inesperado ao publicar no Instagram"
        db.commit()
        db.refresh(publication)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Erro inesperado ao publicar no Instagram",
        ) from exc

    db.commit()
    db.refresh(publication)
    return publication


@router.delete("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
def instagram_disconnect(
    _admin: Annotated[Admin, Depends(get_current_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    db.query(InstagramAccount).delete()
    db.commit()
