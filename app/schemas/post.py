from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.post import ContentStatus, PostCategory


# Limits mirror the column sizes, so oversized input is rejected with a 422
# instead of surfacing as a database error.
class PostBase(BaseModel):
    titulo: str = Field(max_length=220)
    autor: str = Field(max_length=120)
    categoria: PostCategory
    resumo: str | None = Field(default=None, max_length=500)
    subtitulo: str | None = Field(default=None, max_length=255)
    conteudo: str
    imagem_capa_url: str | None = Field(default=None, max_length=500)
    status: ContentStatus = ContentStatus.draft
    publicado_em: datetime | None = None


class PostCreate(PostBase):
    pass


class PostUpdate(BaseModel):
    titulo: str | None = Field(default=None, max_length=220)
    autor: str | None = Field(default=None, max_length=120)
    categoria: PostCategory | None = None
    resumo: str | None = Field(default=None, max_length=500)
    subtitulo: str | None = Field(default=None, max_length=255)
    conteudo: str | None = None
    imagem_capa_url: str | None = Field(default=None, max_length=500)
    status: ContentStatus | None = None
    publicado_em: datetime | None = None


class PostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    slug: str
    autor: str
    categoria: PostCategory
    resumo: str | None = None
    subtitulo: str | None = None
    conteudo: str
    imagem_capa_url: str | None = None
    status: ContentStatus
    publicado_em: datetime | None = None
    criado_em: datetime
    atualizado_em: datetime | None = None
