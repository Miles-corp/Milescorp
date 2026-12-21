"""DEC-070/071. Never provision production storage from the application."""
import os
from pathlib import Path
import stat

MOUNT = Path("/var/lib/miles-data")
STATE = MOUNT / "miles-api-m048"
DATABASE = STATE / "qualification.db"
LOG = STATE / "api.log"


def _private(path: Path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not kind or (info.st_uid, info.st_gid) != (950, 950)
            or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600)
            or (not directory and info.st_nlink != 1)
            or info.st_dev != MOUNT.stat().st_dev):
        raise PermissionError("Invalid persistent storage ownership, type or mode")


def check_storage(database, log, *, require_database=False):
    if str(database) != str(DATABASE) or str(log) != str(LOG):
        raise ValueError("Unexpected production path")
    if os.geteuid() != 950 or os.getegid() != 950 or set(os.getgroups()) - {950}:
        raise PermissionError("Expected service identity 950:950 without extra groups")
    if MOUNT.resolve(strict=True) != MOUNT or MOUNT.stat().st_dev == Path("/").stat().st_dev:
        raise RuntimeError("Missing separate persistent mount")
    # Bind mounts can be genuine mount points even when ismount() says otherwise.
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    types = {row.split(" - ", 1)[1].split()[0] for row in mounts
             if row.split()[4] == str(MOUNT)}
    if not types or types & {"tmpfs", "ramfs", "overlay", "rootfs"}:
        raise RuntimeError("Missing persistent filesystem")
    _private(STATE, directory=True)
    if not os.access(STATE, os.R_OK | os.W_OK | os.X_OK):
        raise PermissionError("Persistent directory inaccessible")
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = Path(str(DATABASE) + suffix)
        if os.path.lexists(path):
            if suffix and not os.path.lexists(DATABASE):
                raise RuntimeError("Orphan SQLite sidecar")
            _private(path)
        elif not suffix and require_database:
            raise RuntimeError("Database disappeared")
    if os.path.lexists(LOG):
        _private(LOG)


def ensure_database(path):
    """Exclusive first creation. SQLite subsequently opens without CREATE."""
    if not os.path.lexists(path):
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
