import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import settings


def _clean_nick(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("Имя не может быть пустым")
    return v


def _check_ids(ids: list[int]) -> list[int]:
    if any(i < 0 or i >= settings.souvenir_count for i in ids):
        raise ValueError(f"Номер сувенира должен быть от 0 до {settings.souvenir_count - 1}")
    return sorted(set(ids))


class NicknameIn(BaseModel):
    nickname: str = Field("Игрок", min_length=1, max_length=20)

    @field_validator("nickname")
    @classmethod
    def strip_nickname(cls, v: str) -> str:
        return _clean_nick(v)


LOGIN_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


class PlayerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    nickname: str
    login: str | None
    registered: bool
    best_score: int
    runs_count: int
    souvenirs: list[int]


class PlayerCreated(PlayerOut):
    token: str = Field(description="Секретный токен: показывается один раз, сохраните его в игре")


class SouvenirsIn(BaseModel):
    souvenir_ids: list[int] = Field(max_length=settings.souvenir_count)

    @field_validator("souvenir_ids")
    @classmethod
    def valid_ids(cls, ids: list[int]) -> list[int]:
        return _check_ids(ids)


class RunIn(BaseModel):
    score: int = Field(ge=0, description="Очки за маршрут")
    souvenir_ids: list[int] = Field(default_factory=list, max_length=3)

    @field_validator("score")
    @classmethod
    def valid_score(cls, v: int) -> int:
        if v > settings.max_score:
            raise ValueError(f"За маршрут нельзя набрать больше {settings.max_score} очков")
        if v % 10:
            raise ValueError("Очки кратны 10")
        return v

    @field_validator("souvenir_ids")
    @classmethod
    def valid_ids(cls, ids: list[int]) -> list[int]:
        return _check_ids(ids)


class LeaderboardRow(BaseModel):
    rank: int
    nickname: str
    best_score: int
    souvenirs_count: int


class RegisterIn(BaseModel):
    login: str = Field(description="Логин: 3–30 символов, латинские буквы, цифры, _ . -")
    password: str = Field(min_length=8, max_length=72, description="Пароль: от 8 символов")
    nickname: str | None = Field(None, min_length=1, max_length=20, description="Имя в рейтинге")

    @field_validator("login")
    @classmethod
    def valid_login(cls, v: str) -> str:
        if not LOGIN_RE.match(v):
            raise ValueError("Логин: 3–30 символов, только латинские буквы, цифры, _ . -")
        return v.lower()

    @field_validator("nickname")
    @classmethod
    def valid_nickname(cls, v: str | None) -> str | None:
        return None if v is None else _clean_nick(v)


class LoginIn(BaseModel):
    login: str
    password: str

    @field_validator("login")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.strip().lower()
