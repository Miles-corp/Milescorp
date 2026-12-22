#!/bin/bash
# MILES API M048.2-B - preparation persistante (oneshot root, idempotent).
#
# Execute a chaque demarrage avant miles-api-m048.service :
# - verifie l'identite reelle du volume MILES_DATA (partition dediee, ext4,
#   distincte du rootfs) ;
# - cree/verifie les repertoires persistants (0700 950:950 et 0700 root:root) ;
# - verifie private.env (0600 root:root) et sa configuration (sans l'afficher) ;
# - regenere le drop-in reseau volatile /run (IPAddressAllow ESP32/32) ;
# - recharge systemd.
# Aucun repli sur le rootfs ; toute anomalie fait echouer l'unite.
set -uo pipefail

DATA=/var/lib/miles-data
STATE="$DATA/miles-api-m048"
CFGDIR="$DATA/system/miles-api-m048"
ENVFILE="$CFGDIR/private.env"
DROPIN_DIR=/run/systemd/system/miles-api-m048.service.d
DROPIN="$DROPIN_DIR/20-network.conf"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
fail() { log "ERREUR: $*"; exit 1; }

[[ "${EUID:-$(id -u)}" -eq 0 ]] || fail "root requis"

# 1. Compte statique miles-api 950:950 (cree par sysusers au provisionnement).
UID_API="$(id -u miles-api 2>/dev/null || true)"
GID_API="$(id -g miles-api 2>/dev/null || true)"
[[ "$UID_API" == "950" && "$GID_API" == "950" ]] || fail "compte miles-api 950:950 absent"

# 2. Identite reelle du volume persistant.
mountpoint -q "$DATA" || fail "MILES_DATA non monte"
SRC="$(findmnt -nro SOURCE --target "$DATA" 2>/dev/null || true)"
FSTYPE="$(findmnt -nro FSTYPE --target "$DATA" 2>/dev/null || true)"
[[ -n "$SRC" && "$FSTYPE" == "ext4" ]] || fail "type de volume persistant invalide"
[[ -b /dev/disk/by-partlabel/MILES_DATA ]] || fail "partition MILES_DATA absente"
[[ "$(readlink -f "$SRC")" == "$(readlink -f /dev/disk/by-partlabel/MILES_DATA)" ]] || fail "volume persistant inattendu"
[[ "$(stat -c %d "$DATA")" != "$(stat -c %d /)" ]] || fail "MILES_DATA est sur le rootfs"

# 3. Repertoires persistants (creation exclusive ou verification stricte).
ensure_private_dir() {
    local path="$1" expected="$2"
    if [[ -L "$path" ]]; then
        fail "lien symbolique refuse: $path"
    fi
    if [[ -e "$path" ]]; then
        [[ -d "$path" ]] || fail "repertoire attendu: $path"
        [[ "$(stat -c '%u:%g %a' "$path")" == "$expected" ]] || fail "permissions invalides: $path"
    else
        local owner group mode
        owner="${expected%%:*}"
        group="$(echo "$expected" | sed 's/^[^:]*://; s/ .*$//')"
        mode="$(echo "$expected" | sed 's/.* //')"
        install -d -m "$mode" -o "$owner" -g "$group" "$path" || fail "creation impossible: $path"
    fi
}
ensure_private_dir "$STATE" "950:950 700"
ensure_private_dir "$CFGDIR" "0:0 700"

# 4. Configuration privee (fichier root:root 0600, non symlink, cles validees).
[[ -f "$ENVFILE" && ! -L "$ENVFILE" ]] || fail "private.env absent ou invalide"
[[ "$(stat -c '%u:%g %a' "$ENVFILE")" == "0:0 600" ]] || fail "permissions private.env invalides"
ESP32_IP="$(/usr/bin/python3 -I - "$ENVFILE" <<'PY'
import ipaddress
import re
import sys

ALLOWED = {
    "ESP32_HOST", "ESP32_PORT", "MILES_ESP32_DEVICE_ID",
    "MILES_ESP32_SENSORS_ENABLED", "MILES_SENSOR_INTERVAL",
    "MILES_SENSOR_TIMEOUT", "MILES_SENSOR_BACKOFF_MAX",
}
REQUIRED = ALLOWED
values = {}
try:
    with open(sys.argv[1], "r", encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError("ligne invalide")
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if key not in ALLOWED:
                raise ValueError("cle non autorisee")
            if key in values:
                raise ValueError("cle dupliquee")
            values[key] = value
    if not REQUIRED.issubset(values):
        raise ValueError("configuration incomplete")
    ip = ipaddress.IPv4Address(values["ESP32_HOST"])
    if not any(ip in ipaddress.IPv4Network(net) for net in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    )):
        raise ValueError("ESP32_HOST doit etre une IPv4 LAN privee")
    port = int(values["ESP32_PORT"])
    if not 1 <= port <= 65535:
        raise ValueError("port invalide")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", values["MILES_ESP32_DEVICE_ID"]):
        raise ValueError("identite ESP32 invalide")
    if values["MILES_ESP32_SENSORS_ENABLED"].lower() != "true":
        raise ValueError("connecteur capteurs requis")
    interval = float(values["MILES_SENSOR_INTERVAL"])
    timeout = float(values["MILES_SENSOR_TIMEOUT"])
    backoff = float(values["MILES_SENSOR_BACKOFF_MAX"])
    if not (0.25 <= interval <= 300 and 0.1 <= timeout <= 30
            and 1 <= backoff <= 600 and backoff >= interval):
        raise ValueError("parametres capteurs invalides")
except Exception as exc:
    print("configuration privee invalide: %s" % type(exc).__name__, file=sys.stderr)
    sys.exit(1)
print(str(ip))
PY
)" || fail "configuration privee invalide"
[[ "$ESP32_IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || fail "adresse ESP32 invalide"

# 5. Drop-in reseau volatile (regenere a chaque demarrage car /run est volatil).
install -d -m 0755 -o root -g root "$DROPIN_DIR" || fail "creation drop-in impossible"
TMP_DROPIN="$DROPIN.tmp.$$"
umask 022
{
    echo "# Genere par miles-api-m048-prepare a chaque demarrage (/run volatil)."
    echo "[Service]"
    echo "IPAddressDeny=any"
    echo "IPAddressAllow=localhost"
    echo "IPAddressAllow=$ESP32_IP/32"
} > "$TMP_DROPIN" || fail "ecriture drop-in impossible"
chown root:root "$TMP_DROPIN" && chmod 0644 "$TMP_DROPIN" || { rm -f "$TMP_DROPIN"; fail "permissions drop-in impossibles"; }
mv -f "$TMP_DROPIN" "$DROPIN" || { rm -f "$TMP_DROPIN"; fail "installation drop-in impossible"; }

# 6. Rechargement systemd pour appliquer le drop-in avant le service.
/usr/bin/systemctl daemon-reload || fail "daemon-reload impossible"

log "preparation OK (volume MILES_DATA, permissions, configuration, filtre reseau /32)"
exit 0
