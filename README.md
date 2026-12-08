# Postais da Parnaiba API

Backend FastAPI para o site **Postais da Parnaiba**, um museu digital de fotos
historicas com conteudo editorial.

## Stack

- FastAPI
- PostgreSQL + SQLAlchemy
- Pydantic v2
- Poetry
- Ruff
- Taskipy
- Pytest

## Setup

```bash
cp .env.example .env
poetry install
poetry shell
```

Edite o `DATABASE_URL` no `.env` para apontar para seu PostgreSQL.

Crie um administrador:

```bash
python scripts/create_admin.py
```

Rode a API:

```bash
task dev
```

A documentacao interativa fica em:

- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/redoc`

## Tasks

```bash
task dev     # inicia o servidor local
task lint    # roda ruff check
task format  # formata com ruff format
task test    # roda pytest
```

## Autenticacao

Login:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"sua-senha"}'
```

Use o token retornado nas rotas administrativas:

```bash
Authorization: Bearer SEU_TOKEN
```

## Exemplos de rotas

Criar postal:

```bash
curl -X POST http://127.0.0.1:8000/postais \
  -H "Authorization: Bearer SEU_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "titulo": "Porto das Barcas",
    "descricao": "Registro historico do Porto das Barcas.",
    "imagem_url": "https://example.com/porto.jpg",
    "epoca": "Anos 1940",
    "localizacao": "Parnaiba, PI"
  }'
```

Listar postais:

```bash
curl "http://127.0.0.1:8000/postais?page=1&size=10"
```

Criar post:

```bash
curl -X POST http://127.0.0.1:8000/posts \
  -H "Authorization: Bearer SEU_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "titulo": "A Parnaiba antiga",
    "autor": "Equipe editorial",
    "categoria": "cronica",
    "conteudo": "# Memoria\nTexto em markdown.",
    "imagem_capa_url": "https://example.com/capa.jpg",
    "publicado_em": "2026-06-10T12:00:00Z"
  }'
```

Listar posts por categoria:

```bash
curl "http://127.0.0.1:8000/posts?categoria=cronica&page=1&size=10"
```

Upload de imagem:

```bash
curl -X POST http://127.0.0.1:8000/upload \
  -H "Authorization: Bearer SEU_TOKEN" \
  -F "file=@foto.jpg"
```

## Visibilidade do conteudo

As rotas de leitura aceitam token opcional:

- **Sem token** (visitante): `GET /posts` e `GET /posts/{id ou slug}` devolvem
  apenas posts `published` com `publicado_em` ja vencido; rascunhos, agendados
  e arquivados respondem 404. `GET /timeline-events` devolve apenas eventos
  com `publicado=true`.
- **Com token de admin**: tudo e devolvido, e os filtros `status` e
  `publicados_only` funcionam.

Postais sao sempre publicos.

## Regras de edicao de posts

- `publicado_em` e preenchido quando o post passa a `published` e nao muda em
  edicoes seguintes.
- O slug acompanha o titulo enquanto o post e `draft` ou `scheduled`. Depois
  de publicado ou arquivado o slug fica fixo, para nao quebrar links.
- Posts `scheduled` nao sao publicados automaticamente; e preciso mudar o
  status para `published`.

## Limite de tentativas de login

`POST /auth/login` e `POST /auth/change-password` aceitam 5 chamadas por
minuto por cliente. O IP do cliente vem do cabecalho indicado em
`CLIENT_IP_HEADER`, que deve ser um cabecalho definido pelo proxy e que o
cliente nao consiga forjar:

| Ambiente | Valor |
|---|---|
| Render | `CF-Connecting-IP` (ja definido no `render.yaml`) |
| VPS com o nginx do projeto | `X-Real-IP` (ja definido no `docker-compose.yml`) |
| Desenvolvimento local | vazio (usa o IP da conexao) |

`X-Forwarded-For` nao e confiavel: o Render mantem o valor enviado pelo
cliente. Por isso a imagem de producao roda o uvicorn com `--no-proxy-headers`.

## Cabecalhos e validacao

- Todas as respostas levam `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY` e `Referrer-Policy: no-referrer`. Em producao
  (`ENVIRONMENT=production`) tambem `Strict-Transport-Security`, e fora do modo
  debug uma `Content-Security-Policy` que nao permite carregar nada.
- `/docs`, `/redoc` e `/openapi.json` so existem com `DEBUG=true`.
- Os schemas limitam o tamanho dos campos de acordo com as colunas do banco;
  valores maiores respondem 422.
- `link_externo` dos eventos precisa comecar com `http://` ou `https://`.

## Categorias de posts

- `cronica`
- `noticia`
- `manchete`
- `estudo`

## Deploy (VPS com Docker)

O frontend deve ficar em `../Postais-da-Parnaiba` (ao lado deste diretório), pois
o nginx o serve como arquivos estáticos.

```bash
# 1. Clone os dois repositórios como diretórios irmãos
mkdir -p /opt/postais && cd /opt/postais
git clone https://github.com/MartinsSallys/Backend-Postais-da-Parnaiba.git Backend-Postais_da_Parnaiba
git clone https://github.com/MartinsSallys/Postais-da-Parnaiba.git Postais-da-Parnaiba

# 2. Entre no backend e rode o deploy
cd Backend-Postais_da_Parnaiba
bash deploy.sh                 # HTTP (por IP)
# ou
bash deploy.sh seudominio.com  # HTTPS com Let's Encrypt
```

O `deploy.sh` cria o `.env`, gera `SECRET_KEY` e `POSTGRES_PASSWORD`, pede a
senha do admin e configura o SSL quando um domínio é informado.

Verificações úteis:

```bash
curl http://localhost/api/health   # {"status":"ok"}
make logs                          # logs dos containers
make status                        # status dos containers
```

## Deploy (Render)

O `render.yaml` descreve o servico. Segredos (`DATABASE_URL`, `SECRET_KEY`,
`ADMIN_*`, `CORS_ORIGINS`, `CLOUDINARY_*`) sao preenchidos no painel do Render.
Se o servico nao foi criado pelo blueprint, confirme tambem que
`CLIENT_IP_HEADER=CF-Connecting-IP` existe no painel.
