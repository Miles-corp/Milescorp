"""Offline transactional migration. Always supply the explicit database path."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from app.services.schema import initialize_schema
from app.services.storage import DATABASE, LOG, MOUNT, check_storage, ensure_database


def migrate_v020(db_path: str) -> bool:
    try:
        path = Path(db_path)
        if not path.is_absolute() or path.resolve() != path or not path.parent.is_dir():
            raise ValueError("Explicit absolute path with existing parent required")
        env = os.environ.get("MILES_ENV", "development")
        if env not in {"development", "test", "production"}:
            raise ValueError("Invalid environment")
        production = env == "production" or MOUNT in path.parents
        if production:
            check_storage(path, LOG)
        ensure_database(path)
        if not path.is_file():
            raise ValueError("Invalid file")
        if production:
            check_storage(path, LOG, require_database=True)
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)) as conn:
            conn.execute("PRAGMA synchronous=FULL")
            initialize_schema(conn, connector=production, strict=production)
        print("Migration v0.2.0 successful")
        return True
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        print("Migration rejected:", type(exc).__name__)
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    if os.name == "posix":
        os.umask(0o077)
    raise SystemExit(0 if migrate_v020(str(args.database)) else 1)
