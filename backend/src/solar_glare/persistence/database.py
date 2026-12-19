import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def _database_url() -> str:
    configured = os.environ.get("SOLAR_GLARE_DATABASE_URL")
    if configured:
        return configured
    data_dir = Path(os.environ.get("SOLAR_GLARE_DATA_DIR", "backend/data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(data_dir / 'solar_glare.sqlite3').resolve().as_posix()}"


DATA_DIR = Path(os.environ.get("SOLAR_GLARE_DATA_DIR", "backend/data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = _database_url()
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
