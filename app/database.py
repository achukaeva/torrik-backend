from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import settings

kwargs = {"pool_pre_ping": True}  # проверять соединение: бесплатные базы «засыпают» и рвут связь
if settings.database_url.startswith("sqlite"):
    kwargs = {"connect_args": {"check_same_thread": False}}
    if ":memory:" in settings.database_url:  # для тестов: одна общая память
        kwargs["poolclass"] = StaticPool

try:
    engine = create_engine(settings.database_url, **kwargs)
except Exception as e:  # понятное сообщение в логах вместо загадочного «status 1»
    print(f"ОШИБКА: адрес базы DATABASE_URL выглядит неверно ({type(e).__name__}). Проверьте его.", flush=True)
    raise
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
