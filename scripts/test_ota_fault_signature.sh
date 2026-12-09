#!/usr/bin/env bash
# Test de refus d'un manifeste altere (signature invalide), dans la sandbox.
# A executer en root dans MilesBox, avec le serveur de mise a jour local actif.
set -euo pipefail

SRC=/mnt/c/Users/StanC/Desktop/Milescorp/releases/updates
FAULT=/tmp/ota-fault-signature
CONFIG=/etc/miles-update/config.json
BACKUP=/tmp/ota-config-backup.json
PORT=8091
PIDFILE=/tmp/ota-fault-http.pid

[ -f "$SRC/latest.json" ] || { echo "manifeste local absent"; exit 1; }
[ -f "$SRC/latest.json.sig" ] || { echo "signature locale absente"; exit 1; }
[ -f "$CONFIG" ] || { echo "config helper absente"; exit 1; }

cleanup() {
  if [ -f "$BACKUP" ]; then cp -f "$BACKUP" "$CONFIG"; rm -f "$BACKUP"; fi
  if [ -f "$PIDFILE" ]; then kill "$(cat "$PIDFILE")" 2>/dev/null || true; rm -f "$PIDFILE"; fi
}
trap cleanup EXIT

rm -rf "$FAULT"
mkdir -p "$FAULT"
cp "$SRC/latest.json" "$FAULT/latest.json"
cp "$SRC/latest.json.sig" "$FAULT/latest.json.sig"
sed -i 's/Test local sandbox OTA/MANIFESTE ALTERE/' "$FAULT/latest.json"

if ! curl -fsS --max-time 2 "http://127.0.0.1:$PORT/latest.json" >/dev/null 2>&1; then
  python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$FAULT" \
    >/tmp/ota-fault-http.log 2>&1 &
  echo $! > "$PIDFILE"
  sleep 1
fi

cp -f "$CONFIG" "$BACKUP"
python3 - "$CONFIG" "$PORT" <<'PY'
import json
import sys

path, port = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as handle:
    data = json.load(handle)
data["manifest_url"] = f"http://127.0.0.1:{port}/latest.json"
data["allow_loopback"] = True
with open(path, "w", encoding="utf-8") as handle:
    json.dump(data, handle, indent=2)
    handle.write("\n")
PY

cd /opt/Milescorp
.venv/bin/python - <<'PY'
from app.interface.companion import updates

reply = updates.call("check")
print("reponse:", reply)
assert reply.get("ok") is False, "le manifeste altere a ete accepte"
assert "signature" in str(reply.get("error", "")).lower(), reply
print("signature alteree refusee")
PY

echo "OTA_FAULT_SIGNATURE=OK"
