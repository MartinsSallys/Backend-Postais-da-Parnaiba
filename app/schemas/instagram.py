from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.instagram import InstagramMediaType, InstagramPublicationStatus


class InstagramStatus(BaseModel):
    configured: bool
    connected: bool
    username: str | None = None
    ig_user_id: str | None = None
    conectado_em: datetime | None = None
    token_expires_at: datetime | None = None


class InstagramLoginUrl(BaseModel):
    url: str


class InstagramPublishRequest(BaseModel):
    media_type: InstagramMediaType = InstagramMediaType.feed


class InstagramPublicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    post_id: int
    media_type: InstagramMediaType
    status: InstagramPublicationStatus
    media_id: str | None = None
    erro: str | None = None
    criado_em: datetime
    atualizado_em: datetime | None = None


class InstagramPublishingLimit(BaseModel):
    quota_usage: int | None = None
    config: dict | None = None
