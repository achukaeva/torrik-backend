import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from . import schemas
from .config import settings
from .database import Base, engine, get_db
from .models import Player, Run, Session
from .security import DUMMY_HASH, LoginLimiter, hash_password, hash_token, new_token, verify_password


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        Base.metadata.create_all(engine)  # для MVP достаточно; в большом проекте берут миграции (Alembic)
    except Exception as e:
        print(f"ОШИБКА: не удалось подключиться к базе: {type(e).__name__}: {str(e)[:300]}", flush=True)
        raise
    yield


app = FastAPI(
    title="Торрик: бэкенд",
    description="Регистрация, рейтинг и сохранение прогресса для игры про Нижний Новгород.",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
)
limiter = LoginLimiter()


def bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Нужен заголовок Authorization: Bearer <токен>")
    return authorization.removeprefix("Bearer ").strip()


def current_player(
    authorization: str | None = Header(default=None), db: DbSession = Depends(get_db)
) -> Player:
    session = db.get(Session, hash_token(bearer(authorization)))
    if session is None:
        raise HTTPException(401, "Неверный токен: войдите заново")
    return db.get(Player, session.player_id)


def issue_token(db: DbSession, player: Player) -> str:
    token = new_token()
    db.add(Session(token_hash=hash_token(token), player_id=player.id))
    return token


def with_token(player: Player, token: str) -> schemas.PlayerCreated:
    return schemas.PlayerCreated(**schemas.PlayerOut.model_validate(player).model_dump(), token=token)


@app.get("/", include_in_schema=False)
def game_page():
    return FileResponse(Path(__file__).parent / "static" / "game.html")


@app.get("/test", include_in_schema=False)
def test_page():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health", tags=["служебное"])
def health():
    return {"status": "ok"}


@app.post("/players", response_model=schemas.PlayerCreated, status_code=201, tags=["игрок"])
def create_anonymous_player(body: schemas.NicknameIn, db: DbSession = Depends(get_db)):
    """Гость без логина. Позже может зарегистрироваться и не потерять прогресс."""
    player = Player(id=str(uuid.uuid4()), nickname=body.nickname, souvenirs=[])
    db.add(player)
    token = issue_token(db, player)
    db.commit()
    return with_token(player, token)


@app.post("/auth/register", response_model=schemas.PlayerCreated, status_code=201, tags=["вход"])
def register(
    body: schemas.RegisterIn,
    authorization: str | None = Header(default=None),
    db: DbSession = Depends(get_db),
):
    """Регистрация. Если передать токен гостя, его прогресс останется у зарегистрированного игрока."""
    player = None
    if authorization:
        player = current_player(authorization, db)
        if player.registered:
            raise HTTPException(409, "Вы уже зарегистрированы")
    if db.scalar(select(Player.id).where(Player.login == body.login)):
        raise HTTPException(409, "Этот логин уже занят")
    if player is None:
        player = Player(id=str(uuid.uuid4()), nickname=body.nickname or body.login, souvenirs=[])
    elif body.nickname:
        player.nickname = body.nickname
    player.login = body.login
    player.password_hash = hash_password(body.password)
    db.add(player)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Этот логин уже занят")
    token = issue_token(db, player)
    db.commit()
    return with_token(player, token)


@app.post("/auth/login", response_model=schemas.PlayerCreated, tags=["вход"])
def login(body: schemas.LoginIn, db: DbSession = Depends(get_db)):
    if not limiter.allowed(body.login):
        raise HTTPException(429, "Слишком много неверных попыток. Подождите 5 минут.")
    player = db.scalar(select(Player).where(Player.login == body.login))
    stored = player.password_hash if player and player.password_hash else DUMMY_HASH
    if not (verify_password(body.password, stored) and player):
        limiter.fail(body.login)
        raise HTTPException(401, "Неверный логин или пароль")
    limiter.reset(body.login)
    token = issue_token(db, player)
    db.commit()
    return with_token(player, token)


@app.post("/auth/logout", status_code=204, tags=["вход"])
def logout(
    authorization: str | None = Header(default=None),
    player: Player = Depends(current_player),
    db: DbSession = Depends(get_db),
):
    db.execute(delete(Session).where(Session.token_hash == hash_token(bearer(authorization))))
    db.commit()


@app.get("/players/me", response_model=schemas.PlayerOut, tags=["игрок"])
def get_me(player: Player = Depends(current_player)):
    return player


@app.put("/players/me", response_model=schemas.PlayerOut, tags=["игрок"])
def rename_me(
    body: schemas.NicknameIn, player: Player = Depends(current_player), db: DbSession = Depends(get_db)
):
    player.nickname = body.nickname
    db.commit()
    return player


@app.post("/players/me/souvenirs", response_model=schemas.PlayerOut, tags=["игрок"])
def add_souvenirs(
    body: schemas.SouvenirsIn, player: Player = Depends(current_player), db: DbSession = Depends(get_db)
):
    player.souvenirs = sorted(set(player.souvenirs) | set(body.souvenir_ids))
    db.commit()
    return player


@app.post("/runs", response_model=schemas.PlayerOut, tags=["игра"])
def finish_run(
    body: schemas.RunIn, player: Player = Depends(current_player), db: DbSession = Depends(get_db)
):
    db.add(Run(player_id=player.id, score=body.score))
    player.runs_count += 1
    player.best_score = max(player.best_score, body.score)
    player.souvenirs = sorted(set(player.souvenirs) | set(body.souvenir_ids))
    db.commit()
    return player


@app.get("/leaderboard", response_model=list[schemas.LeaderboardRow], tags=["рейтинг"])
def leaderboard(limit: int = Query(20, ge=1, le=100), db: DbSession = Depends(get_db)):
    rows = db.scalars(
        select(Player)
        .where(Player.runs_count > 0)
        .order_by(Player.best_score.desc(), Player.updated_at.asc())
        .limit(limit)
    ).all()
    return [
        schemas.LeaderboardRow(
            rank=i, nickname=p.nickname, best_score=p.best_score, souvenirs_count=len(p.souvenirs)
        )
        for i, p in enumerate(rows, start=1)
    ]
