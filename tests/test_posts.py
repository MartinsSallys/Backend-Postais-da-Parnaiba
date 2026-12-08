from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.admin import Admin
from app.models.post import ContentStatus
from app.routers.posts import (
    create_post,
    delete_post,
    get_post,
    list_posts,
    update_post,
)
from app.schemas.post import PostCreate, PostUpdate


def test_post_crud_and_unique_slug(db_session: Session, admin: Admin):
    payload = {
        "titulo": "A Parnaiba antiga",
        "autor": "Equipe editorial",
        "categoria": "cronica",
        "conteudo": "# Memoria\nTexto em markdown.",
        "imagem_capa_url": "https://example.com/capa.jpg",
        "status": "draft",
    }

    first = create_post(PostCreate(**payload), db_session, admin)
    assert first.slug == "a-parnaiba-antiga"
    assert first.status == "draft"
    assert first.publicado_em is None

    second = create_post(PostCreate(**payload), db_session, admin)
    assert second.slug == "a-parnaiba-antiga-2"

    page = list_posts(
        db_session,
        page=1,
        size=10,
        status_filter=ContentStatus.draft,
        admin=admin,
    )
    assert page["total"] == 2

    found = get_post(first.slug, db_session, admin)
    assert found.id == first.id

    updated = update_post(
        first.id,
        PostUpdate(titulo="Nova Parnaiba antiga", categoria="estudo"),
        db_session,
        admin,
    )
    assert updated.slug == "nova-parnaiba-antiga"
    assert updated.titulo == "Nova Parnaiba antiga"
    assert updated.categoria == "estudo"

    delete_post(first.id, db_session, admin)

    with pytest.raises(HTTPException) as exc_info:
        get_post(updated.slug, db_session)

    assert exc_info.value.status_code == 404


def test_post_missing_update_returns_404(db_session: Session, admin: Admin):
    with pytest.raises(HTTPException) as exc_info:
        update_post(999, PostUpdate(titulo="Nao existe"), db_session, admin)

    assert exc_info.value.status_code == 404


def test_post_draft_to_published(db_session: Session, admin: Admin):
    post = create_post(
        PostCreate(
            titulo="Teste Publicacao",
            autor="Admin",
            categoria="noticia",
            conteudo="Conteudo teste.",
            status="draft",
        ),
        db_session,
        admin,
    )
    assert post.status == "draft"
    assert post.publicado_em is None

    updated = update_post(post.id, PostUpdate(status="published"), db_session, admin)
    assert updated.status == "published"
    assert updated.publicado_em is not None


def test_post_draft_to_scheduled(db_session: Session, admin: Admin):
    future = datetime.now(UTC) + timedelta(days=7)
    post = create_post(
        PostCreate(
            titulo="Teste Agendamento",
            autor="Admin",
            categoria="estudo",
            conteudo="Conteudo agendado.",
            status="draft",
        ),
        db_session,
        admin,
    )

    updated = update_post(
        post.id,
        PostUpdate(status="scheduled", publicado_em=future),
        db_session,
        admin,
    )
    assert updated.status == "scheduled"
    assert updated.publicado_em is not None


def test_post_published_to_archived(db_session: Session, admin: Admin):
    post = create_post(
        PostCreate(
            titulo="Teste Arquivamento",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo para arquivar.",
            status="published",
        ),
        db_session,
        admin,
    )
    assert post.status == "published"

    updated = update_post(post.id, PostUpdate(status="archived"), db_session, admin)
    assert updated.status == "archived"


def test_public_api_filters_by_status(db_session: Session, admin: Admin):
    create_post(
        PostCreate(
            titulo="Draft Post",
            autor="Admin",
            categoria="cronica",
            conteudo="Rascunho.",
            status="draft",
        ),
        db_session,
        admin,
    )
    create_post(
        PostCreate(
            titulo="Published Post",
            autor="Admin",
            categoria="noticia",
            conteudo="Publicado.",
            status="published",
        ),
        db_session,
        admin,
    )
    create_post(
        PostCreate(
            titulo="Archived Post",
            autor="Admin",
            categoria="estudo",
            conteudo="Arquivado.",
            status="archived",
        ),
        db_session,
        admin,
    )

    public = list_posts(db_session, page=1, size=50, publicados_only=True)
    assert public["total"] == 1
    assert public["items"][0].titulo == "Published Post"

    all_drafts = list_posts(
        db_session, page=1, size=50, status_filter=ContentStatus.draft, admin=admin
    )
    assert all_drafts["total"] == 1
    assert all_drafts["items"][0].titulo == "Draft Post"


def test_existing_data_compatibility(db_session: Session, admin: Admin):
    post = create_post(
        PostCreate(
            titulo="Post existente",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo antigo.",
            status="published",
        ),
        db_session,
        admin,
    )
    assert post.status == "published"
    assert post.publicado_em is not None

    found = get_post(post.slug, db_session)
    assert found.resumo is None
    assert found.subtitulo is None
    assert found.atualizado_em is None


def test_anonymous_visitors_only_see_published_posts(db_session: Session, admin: Admin):
    future = datetime.now(UTC) + timedelta(days=7)
    hidden = [
        create_post(
            PostCreate(
                titulo=f"Oculto {status}",
                autor="Admin",
                categoria="cronica",
                conteudo="Nao publico.",
                status=status,
                publicado_em=future if status == "scheduled" else None,
            ),
            db_session,
            admin,
        )
        for status in ("draft", "scheduled")
    ]
    published = create_post(
        PostCreate(
            titulo="Visivel",
            autor="Admin",
            categoria="cronica",
            conteudo="Publico.",
            status="published",
        ),
        db_session,
        admin,
    )

    anonymous = list_posts(db_session, page=1, size=50)
    assert [p.id for p in anonymous["items"]] == [published.id]

    drafts = list_posts(db_session, page=1, size=50, status_filter=ContentStatus.draft)
    assert all(p.status == "published" for p in drafts["items"])

    assert list_posts(db_session, page=1, size=50, admin=admin)["total"] == 3
    assert get_post(published.slug, db_session).id == published.id

    for post in hidden:
        for identifier in (post.slug, str(post.id)):
            with pytest.raises(HTTPException) as exc_info:
                get_post(identifier, db_session)
            assert exc_info.value.status_code == 404
        assert get_post(post.slug, db_session, admin).id == post.id


def test_editing_published_post_keeps_date_and_slug(db_session: Session, admin: Admin):
    post = create_post(
        PostCreate(
            titulo="Titulo original",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo.",
            status="draft",
        ),
        db_session,
        admin,
    )

    renamed_draft = update_post(
        post.id, PostUpdate(titulo="Titulo do rascunho"), db_session, admin
    )
    assert renamed_draft.slug == "titulo-do-rascunho"

    published = update_post(post.id, PostUpdate(status="published"), db_session, admin)
    first_published_at = published.publicado_em
    assert first_published_at is not None

    edited = update_post(
        post.id,
        PostUpdate(titulo="Titulo novo", status="published"),
        db_session,
        admin,
    )
    assert edited.titulo == "Titulo novo"
    assert edited.slug == "titulo-do-rascunho"
    assert edited.publicado_em == first_published_at
    assert get_post("titulo-do-rascunho", db_session).id == post.id

    archived = update_post(
        post.id,
        PostUpdate(titulo="Titulo arquivado", status="archived"),
        db_session,
        admin,
    )
    assert archived.slug == "titulo-do-rascunho"


def test_publishing_scheduled_post_sets_publication_date_to_now(
    db_session: Session, admin: Admin
):
    future = datetime.now(UTC) + timedelta(days=7)
    post = create_post(
        PostCreate(
            titulo="Agendado",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo.",
            status="scheduled",
            publicado_em=future,
        ),
        db_session,
        admin,
    )

    update_post(post.id, PostUpdate(status="published"), db_session, admin)

    assert get_post(post.slug, db_session).id == post.id


def test_due_scheduled_post_is_published_on_read(db_session: Session, admin: Admin):
    past = datetime.now(UTC) - timedelta(minutes=1)
    post = create_post(
        PostCreate(
            titulo="Agendado no passado",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo.",
            status="scheduled",
            publicado_em=past,
        ),
        db_session,
        admin,
    )
    assert post.status == "scheduled"

    anonymous = list_posts(db_session, page=1, size=50)
    assert [p.id for p in anonymous["items"]] == [post.id]

    db_session.refresh(post)
    assert post.status == "published"
    assert get_post(post.slug, db_session).id == post.id


def test_future_scheduled_post_stays_hidden(db_session: Session, admin: Admin):
    future = datetime.now(UTC) + timedelta(days=7)
    post = create_post(
        PostCreate(
            titulo="Agendado no futuro",
            autor="Admin",
            categoria="cronica",
            conteudo="Conteudo.",
            status="scheduled",
            publicado_em=future,
        ),
        db_session,
        admin,
    )

    anonymous = list_posts(db_session, page=1, size=50)
    assert anonymous["items"] == []

    db_session.refresh(post)
    assert post.status == "scheduled"
