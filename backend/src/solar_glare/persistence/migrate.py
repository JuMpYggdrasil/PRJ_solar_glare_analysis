from pathlib import Path

from alembic import command
from alembic.config import Config


def upgrade_database() -> None:
    backend_dir = Path(__file__).resolve().parents[3]
    config = Config(str(backend_dir / "alembic.ini"))
    command.upgrade(config, "head")
