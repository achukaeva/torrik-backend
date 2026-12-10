"""Настройки читаются из переменных окружения, чтобы код не менялся при переезде на хостинг."""
import os
import re


def _db_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./torrik.db").strip().strip("'\"")
    if url.startswith("psql "):  # Neon показывает команду psql '<адрес>', а нужен только адрес
        url = url[5:].strip().strip("'\"")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)  # драйвер указываем явно
    return re.sub(r"channel_binding=[^&]*&?", "", url).rstrip("?&")  # этот параметр часто мешает


class Settings:
    database_url: str = _db_url()
    souvenir_count: int = int(os.getenv("SOUVENIR_COUNT", "42"))  # сувениров в игре
    max_score: int = int(os.getenv("MAX_SCORE", "110"))  # 4 вопроса по 20 + 3 факта по 10
    cors_origins: list[str] = os.getenv("CORS_ORIGINS", "*").split(",")


settings = Settings()
