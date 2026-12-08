from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TimelineEventBase(BaseModel):
    titulo: str = Field(max_length=255)
    subtitulo: str | None = Field(default=None, max_length=255)
    data_evento: str = Field(max_length=50)
    descricao: str
    imagem_url: str | None = Field(default=None, max_length=500)
    link_externo: str | None = Field(default=None, max_length=500)
    ordem: int = 0
    publicado: bool = True


class _HttpLinkOnly(BaseModel):
    """The link is rendered as an href, so schemes like javascript: are refused."""

    @field_validator("link_externo", check_fields=False)
    @classmethod
    def link_must_be_http(cls, value: str | None) -> str | None:
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("O link externo deve comecar com http:// ou https://")
        return value


class TimelineEventCreate(_HttpLinkOnly, TimelineEventBase):
    pass


class TimelineEventUpdate(_HttpLinkOnly):
    titulo: str | None = Field(default=None, max_length=255)
    subtitulo: str | None = Field(default=None, max_length=255)
    data_evento: str | None = Field(default=None, max_length=50)
    descricao: str | None = None
    imagem_url: str | None = Field(default=None, max_length=500)
    link_externo: str | None = Field(default=None, max_length=500)
    ordem: int | None = None
    publicado: bool | None = None


class TimelineEventResponse(TimelineEventBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    criado_em: datetime
    atualizado_em: datetime | None = None
