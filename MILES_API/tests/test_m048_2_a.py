"""Production invariants, using disposable files and a killed migration."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services.schema import initialize_schema
from app.services.storage import DATABASE, LOG

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config(monkeypatch):
    for key in Settings.model_fields:
        monkeypatch.delenv(key, raising=False)
    return dict(MILES_ENV="production", MILES_DATABASE_PATH=str(DATABASE),
                MILES_LOG_PATH=str(LOG), MILES_ESP32_SENSORS_ENABLED=True,
                MILES_API_HOST="127.0.0.1", MILES_API_PORT=18471,
                ESP32_HOST="10.0.0.1", ESP32_PORT=80,
                MILES_ESP32_DEVICE_ID="02:00:00:00:00:01",
                MILES_SENSOR_INTERVAL=1, MILES_SENSOR_TIMEOUT=2, MILES_SENSOR_BACKOFF_MAX=8)


@pytest.mark.parametrize("key,value", [
    ("MILES_API_HOST", "0.0.0.0"), ("MILES_API_PORT", 8000),
    ("MILES_DATABASE_PATH", ":memory:"), ("MILES_LOG_PATH", "/tmp/api.log"),
    ("MILES_DATABASE_PATH", "./data/miles.db"), ("ESP32_HOST", "127.0.0.1"),
    ("ESP32_HOST", ""), ("MILES_ESP32_SENSORS_ENABLED", False),
    ("MILES_ESP32_DEVICE_ID", None), ("MILES_SENSOR_INTERVAL", None),
    ("MILES_ENV", "prod"), ("ESP32_PORT", None),
])
def test_config(config, key, value):
    assert Settings(_env_file=None, **config).MILES_ENV == "production"
    if value is None:
        del config[key]
    else:
        config[key] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **config)


@pytest.mark.parametrize("bad", ["future", "foreign", "incomplete", "corrupt", "extra_trigger"])
def test_preserve_unusable(tmp_path, bad):
    path = tmp_path / "test.db"
    with closing(sqlite3.connect(path)) as c:
        if bad == "future":
            initialize_schema(c)
            c.execute("PRAGMA user_version=4")
        elif bad == "foreign":
            c.execute("CREATE TABLE unrelated(id)")
        elif bad == "incomplete":
            c.execute("PRAGMA user_version=3")
        elif bad == "extra_trigger":
            initialize_schema(c)
            c.execute("CREATE TRIGGER unexpected AFTER INSERT ON system_events BEGIN SELECT 1; END")
    if bad == "corrupt":
        path.write_bytes(b"not a database" * 100)
    before = path.read_bytes()
    with closing(sqlite3.connect(path)) as c, pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        initialize_schema(c, connector=True, strict=True)
    assert path.read_bytes() == before


def test_interrupted_upgrade(tmp_path):
    path = tmp_path / "test.db"
    with closing(sqlite3.connect(path)) as c, c:
        initialize_schema(c)
        c.execute("INSERT INTO system_events(timestamp,event_type,message) VALUES ('t','test','keep')")
    child = """
import os, sqlite3, sys
from app.services.schema import initialize_schema
c = sqlite3.connect(sys.argv[1])
def stop(action, key, value, *unused):
    if action == sqlite3.SQLITE_PRAGMA and key == "user_version" and value == "3":
        os._exit(77)
    return sqlite3.SQLITE_OK
c.set_authorizer(stop)
initialize_schema(c, connector=True, strict=True)
"""
    assert subprocess.run([sys.executable, "-c", child, str(path)], cwd=ROOT).returncode == 77
    with closing(sqlite3.connect(path)) as c:
        assert c.execute("PRAGMA user_version").fetchone() == (2,)
        assert not c.execute("SELECT 1 FROM sqlite_schema WHERE name='esp_motion'").fetchall()
        for _ in range(2):
            initialize_schema(c, connector=True, strict=True)
        assert c.execute("PRAGMA user_version").fetchone() == (3,)
        assert c.execute("SELECT message FROM system_events").fetchall() == [("keep",)]


@pytest.mark.parametrize("args", [[], ["local.db"], ["missing/test.db"], ["wrong.db"]])
def test_cli_no_fallback(tmp_path, args):
    command = [sys.executable, str(ROOT / "migrate_0.2.0.py")]
    if args and args[0] != "local.db":
        args = [str(tmp_path / args[0])]
    result = subprocess.run(command + args, cwd=tmp_path, env=dict(os.environ, MILES_ENV="production"))
    assert result.returncode != 0
    assert not list(tmp_path.iterdir())
