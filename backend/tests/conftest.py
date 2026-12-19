import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


_test_data = TemporaryDirectory(prefix="solar-glare-tests-")
_test_path = Path(_test_data.name)
os.environ["SOLAR_GLARE_DATA_DIR"] = str(_test_path)
os.environ["SOLAR_GLARE_DATABASE_URL"] = f"sqlite:///{(_test_path / 'test.sqlite3').as_posix()}"


def pytest_sessionfinish():
    database = sys.modules.get("solar_glare.persistence.database")
    if database is not None:
        database.engine.dispose()
    _test_data.cleanup()
