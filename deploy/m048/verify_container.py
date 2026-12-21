"""Disposable Docker test only. Run with --network none, fresh volume or no mount."""
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile

mount = Path("/var/lib/miles-data")
state = mount / "miles-api-m048"
base = Path("/opt/miles-api-m048")
if (not __debug__ or not Path("/.dockerenv").exists() or os.getuid() != 0
        or set(os.listdir("/sys/class/net")) != {"lo"} or base.exists()
        or (mount.exists() and any(mount.iterdir()))):
    raise SystemExit("Require empty isolated container")
bundle = Path("/work/unpacked")
bundle.mkdir()
with tarfile.open(sys.argv[1]) as archive:
    names = archive.getnames()
    assert len(set(names)) == len(names)
    assert all(t.isfile() and t.mode == 0o644 and t.uid == t.gid == 0 for t in archive)
    archive.extractall(bundle, filter="data")
subprocess.run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], cwd=bundle, check=True)
assert {line[66:] for line in (bundle / "SHA256SUMS").read_text().splitlines()} == set(names) - {"SHA256SUMS"}
assert {p.name for p in bundle.iterdir()} == {
    "app", "config", "systemd", "requirements.lock", "wheels", "MANIFEST.json", "README.md", "SHA256SUMS"}
print("archive OK", len(names))
base.mkdir()
venv = base / "venv"
subprocess.run(["python3", "-m", "venv", venv], check=True)
pip = [venv / "bin/python", "-I", "-m", "pip", "--isolated"]
install = pip + ["install", "--no-cache-dir", "--no-index", "--only-binary=:all:", "--require-hashes",
                 "--find-links=wheels", "-q", "-r", "requirements.lock"]
subprocess.run(install, cwd=bundle, check=True)
subprocess.run(pip + ["check"], check=True)
wheel = min((bundle / "wheels").iterdir(), key=lambda p: p.stat().st_size)
with wheel.open("ab") as f:
    f.write(b"changed")
result = subprocess.run(install + ["--ignore-installed", "--dry-run"], cwd=bundle, capture_output=True)
assert result.returncode and b"HASHES" in result.stderr.upper()
print("offline OK, modified wheel rejected")
unit = bundle / "systemd/miles-api-m048.service"
subprocess.run(["systemd-analyze", "verify", unit], check=True)
print("unit verify OK")
env = {}
for line in unit.read_text().splitlines():
    if line.startswith("Environment="):
        env.update(item.split("=", 1) for item in shlex.split(line[12:]))
private = dict(line.split("=", 1) for line in (bundle / "config/private.env.example").read_text().splitlines()
               if line and not line.startswith("#"))
private.update(ESP32_HOST="10.0.0.1", MILES_ESP32_DEVICE_ID="02:00:00:00:00:01")
slot_b = Path("/opt/slot-b")
for slot in (base, slot_b):
    shutil.copytree(bundle / "app", slot / "app")
    for path in slot.rglob("*"):
        if not path.is_symlink():
            assert path.stat().st_uid == 0 and not path.stat().st_mode & 0o022

probe = """
import asyncio, os, sys
from pathlib import Path
sys.path.insert(0, os.getcwd())
from app.production import app
from app.services.database import db
from app.services.storage import DATABASE
from httpx import ASGITransport, AsyncClient
async def run():
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://localhost') as client:
            response = await client.get('/api/v1/health')
            assert response.status_code == 200 and response.json()['version']=='0.2.0'
        conn = db._get_connection()
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 3
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert [x[0] for x in conn.execute("SELECT message FROM system_events WHERE event_type='slot' ORDER BY id")] == list(sys.argv[1])
        db.log_event('slot', sys.argv[2])
        for ext in ('','-wal','-shm'):
            st = Path(str(DATABASE)+ext).stat()
            assert (st.st_uid, st.st_gid, st.st_mode & 0o777) == (950, 950, 0o600)
asyncio.run(run())
"""


def run(label, expected="", slot=base, history="", mark="A", config=private):
    result = subprocess.run([venv / "bin/python", "-I", "-B", "-c", probe, history, mark],
                            cwd=slot, user=950, group=950, extra_groups=[], env=env | config,
                            timeout=30, capture_output=True, text=True)
    if expected:
        assert result.returncode and expected in result.stderr, (label, result.stderr[-350:])
    elif result.returncode:
        raise RuntimeError(label, result.stderr[-450:])
    assert not (slot / "data").exists() and not (slot / "logs").exists()
    print(label, "OK")


if not mount.is_mount():
    mount.mkdir(parents=True, exist_ok=True)
    run("rootfs refused", "Missing separate persistent mount")
    assert not state.exists()
    sys.exit(0)

run("missing config", "Incomplete production configuration", config={})
run("missing state", "FileNotFoundError")
assert not state.exists()
state.mkdir(mode=0o700)
run("wrong owner", "PermissionError")
os.chown(state, 950, 950)
state.chmod(0)
run("inaccessible", "PermissionError")
state.chmod(0o700)
assert not list(state.iterdir())
db = state / "qualification.db"
db.symlink_to("/tmp/fallback.db")
run("symlink", "PermissionError")
assert not Path("/tmp/fallback.db").exists()
db.unlink()
run("slot A")
run("slot B", slot=slot_b, history="A", mark="B")
run("return A", history="AB")
db.chmod(0o644)
run("exposed database", "PermissionError")
db.chmod(0o600)
db.rename(state / "saved")
Path(str(db) + "-wal").touch()
run("orphan wal", "Orphan SQLite sidecar")
assert not db.exists()
