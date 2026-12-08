from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PostalBase(BaseModel):
    titulo: str = Field(max_length=180)
    descricao: str
    imagem_url: str | None = Field(default=None, max_length=500)
    epoca: str = Field(max_length=120)
    localizacao: str | None = Field(default=None, max_length=180)


class PostalCreate(PostalBase):
    pass


class PostalUpdate(BaseModel):
    titulo: str | None = Field(default=None, max_length=180)
    descricao: str | None = None
    imagem_url: str | None = Field(default=None, max_length=500)
    epoca: str | None = Field(default=None, max_length=120)
    localizacao: str | None = Field(default=None, max_length=180)


class PostalResponse(PostalBase):
    id: int
    criado_em: datetime

    model_config = ConfigDict(from_attributes=True)
