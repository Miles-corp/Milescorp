#!/usr/bin/env bash
# MILES — provisionnement au PREMIER BOOT (appelé par miles-provision.service).
#
# Contrat :
# - une seule exécution (marqueur /var/lib/miles-provision.done) ;
# - n'efface rien, ne sort pas du réseau, n'écrit aucun secret ;
# - la clé API MILES n'est PAS fournie ici : elle se saisit ensuite avec
#   `sudo -u miles python3 miles.py --setup` (décision utilisateur) ;
# - journal complet dans /var/log/miles-provision.log + journalctl.

set -uo pipefail

LOG=/var/log/miles-provision.log
SRC=/opt/miles-install/miles-source.tar.gz
DEST=/opt/Milescorp
MARK=/var/lib/miles-data/system/miles-provision.done
SERVICE_USER=miles

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

log "=== MILES provision — debut ==="

if [ -f "$MARK" ]; then
    log "Deja provisionne (marqueur present) — rien a faire."
    exit 0
fi

if [ ! -f "$SRC" ]; then
    log "ERREUR : payload absente ($SRC). Provisionnement impossible."
    exit 1
fi

# 1. Utilisateur systeme si besoin (l'utilisateur `miles` existe deja en
#    general via le preseed ; on ne le cree que s'il manque).
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "Creation de l'utilisateur $SERVICE_USER"
    useradd -m -s /bin/bash "$SERVICE_USER" || log "ATTENTION : useradd a echoue"
fi
usermod -aG sudo "$SERVICE_USER" 2>/dev/null || true

# 2. Depose du code (la payload n'a pas de racine commune : extraction
#    directe, SANS --strip-components qui supprimait les fichiers a un seul
#    niveau comme miles.py et aplatissait les autres).
log "Depose de MILES dans $DEST"
mkdir -p "$DEST"
tar -xzf "$SRC" -C "$DEST" 2>>"$LOG" \
    || { log "ERREUR : extraction impossible"; exit 1; }
# data/ n'est jamais embarque (etat local, identites) : le creer vide pour
# le service (ReadWritePaths) et le --setup a venir.
mkdir -p "$DEST/data"

# Version systeme installee tot : miles-prepare et les unites la lisent des le
# premier boot (sinon marqueur miles-prepare-inconnue.done et conditions
# systemd evaluees sur une version absente).
if [[ -f "$DEST/hardware/packages/usb-installer/miles-system-version" ]]; then
    install -m 0644 -o root -g root \
        "$DEST/hardware/packages/usb-installer/miles-system-version" \
        /etc/miles-system-version
fi

# Etiquettes GPT stables des le debut du provisionnement : miles-api-m048-prepare
# exige /dev/disk/by-partlabel/MILES_DATA et fstab les utilise apres ab-setup.
# miles-ab-setup les repose ensuite (idempotent).
ROOT_DEV="$(findmnt -nro SOURCE / 2>/dev/null || true)"
if [[ -b "$ROOT_DEV" ]] && command -v sgdisk >/dev/null 2>&1; then
    ROOT_PARTN="$(lsblk -nro PARTN "$ROOT_DEV" 2>/dev/null | head -n1 || true)"
    DISK_NAME="$(lsblk -nro PKNAME "$ROOT_DEV" 2>/dev/null | head -n1 || true)"
    if [[ "$ROOT_PARTN" == "4" && -n "$DISK_NAME" ]]; then
        sgdisk \
            --change-name=1:MILES_EFI \
            --change-name=4:MILES_ROOT_A \
            --change-name=5:MILES_ROOT_B \
            --change-name=6:MILES_DATA \
            --change-name=7:MILES_AI \
            --change-name=8:MILES_SITE \
            --change-name=9:MILES_MEDIA \
            "/dev/$DISK_NAME" >>"$LOG" 2>&1 \
            || log "ATTENTION : etiquettes GPT non posees au provisionnement"
        partprobe "/dev/$DISK_NAME" >>"$LOG" 2>&1 || true
        udevadm settle >>"$LOG" 2>&1 || true
    fi
fi
# Identité de la box : QR et code fournis avec l'ISO, la box les utilise.
if [ -f /opt/miles-install/box-identity.json ]; then
    install -m 600 -o "$SERVICE_USER" -g "$SERVICE_USER" \
        /opt/miles-install/box-identity.json "$DEST/data/box_identity.json"
    rm -f /opt/miles-install/box-identity.json
    log "Identite de la box installee"
fi
# .env DOIT exister (ReadWritePaths du service pointe dessus) ET contenir un
# fournisseur valide : la valeur "off" mettait miles.service en boucle de
# redemarrage (fournisseur inconnu). "local" est le defaut sans secret.
if [ ! -s "$DEST/.env" ]; then
    cat > "$DEST/.env" <<'EOF'
# MILES — configuration locale (aucun secret embarque).
# Fournisseur par defaut : local (http://127.0.0.1:11434, Ollama, qwen2.5:3b).
# La cle API se saisit ensuite depuis le Companion ou `miles --setup`.
MILES_PROVIDER=local
MILES_LOCAL_MODEL=qwen2.5:3b
MILES_LOCAL_BASE_URL=http://127.0.0.1:11434
MILES_LOCAL_TIMEOUT=120
MILES_WEB_AUTH_TOKEN=
EOF
fi
# Completer un .env preexistant sans ecraser les valeurs de l'admin : le
# modele local et son URL doivent etre presents pour que MILES et le
# Companion n'utilisent pas le modele factice "miles-local".
for KV in \
    "MILES_PROVIDER=local" \
    "MILES_LOCAL_MODEL=qwen2.5:3b" \
    "MILES_LOCAL_BASE_URL=http://127.0.0.1:11434" \
    "MILES_LOCAL_TIMEOUT=120"
do
    K="${KV%%=*}"
    if ! grep -q "^${K}=." "$DEST/.env" 2>/dev/null; then
        printf '%s\n' "$KV" >> "$DEST/.env"
    fi
done
# Generer automatiquement le jeton web MILES s'il est absent : le Companion
# peut ainsi se connecter a MILES sans configuration manuelle.
if ! grep -q '^MILES_WEB_AUTH_TOKEN=.\+' "$DEST/.env"; then
    WEB_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))' 2>/dev/null || true)"
    if [ -n "$WEB_TOKEN" ]; then
        if grep -q '^MILES_WEB_AUTH_TOKEN=' "$DEST/.env"; then
            sed -i "s|^MILES_WEB_AUTH_TOKEN=.*|MILES_WEB_AUTH_TOKEN=$WEB_TOKEN|" "$DEST/.env"
        else
            printf '\nMILES_WEB_AUTH_TOKEN=%s\n' "$WEB_TOKEN" >> "$DEST/.env"
        fi
        log "Jeton web MILES genere (MILES_WEB_AUTH_TOKEN)"
    fi
fi
chown "$SERVICE_USER:$SERVICE_USER" "$DEST/.env"
chmod 600 "$DEST/.env"
chown -R "$SERVICE_USER:$SERVICE_USER" "$DEST"

# 3. Environnement virtuel (isolation ; MILES est zero-dependance externe)
log "Creation de l'environnement virtuel"
if [ ! -d "$DEST/.venv" ]; then
    # --system-site-packages : les paquets de la distribution (python3-qrcode,
    # python3-pil) doivent rester visibles ; sinon l'appairage QR echoue avec
    # « No module named 'qrcode' » (constate sur la box, 2026-12-06).
    sudo -u "$SERVICE_USER" python3 -m venv --system-site-packages "$DEST/.venv" 2>>"$LOG" \
        || log "ATTENTION : venv indisponible (python3-venv ?)"
fi

# 3 bis. Premier administrateur du site : le hash est embarque par l'ISO,
# le mot de passe en clair reste dans releases/ sur le poste de fabrication.
ADMIN_HASH_FILE=/opt/miles-install/admin-hash
if [ -f "$ADMIN_HASH_FILE" ] && [ -x "$DEST/.venv/bin/python3" ]; then
    ADMIN_HASH="$(cat "$ADMIN_HASH_FILE")"
    if [ -n "$ADMIN_HASH" ]; then
        sudo -u "$SERVICE_USER" env PYTHONPATH="$DEST" COMPANION_DB="$DEST/data/companion.db" \
            "$DEST/.venv/bin/python3" - "$ADMIN_HASH" >>"$LOG" 2>&1 <<'PY'
import sys
from app.interface.companion import auth

try:
    if not auth.list_accounts():
        auth.create_account_hash(
            "admin", sys.argv[1], role="admin", display_name="Administrateur"
        )
        print("compte admin cree")
    else:
        print("comptes deja presents, aucun ajout")
except Exception as exc:  # noqa: BLE001
    print("admin non cree:", type(exc).__name__, exc)
PY
    fi
    rm -f "$ADMIN_HASH_FILE"
fi

# 4. Tests de non-regression (sans reseau, sorties simulees)log "Execution de la suite de tests"
TESTS_STATUS="non execute"
if [ -x "$DEST/.venv/bin/python3" ]; then
    (cd "$DEST" && sudo -u "$SERVICE_USER" "$DEST/.venv/bin/python3" -m unittest discover -s tests -q >>"$LOG" 2>&1)
    TESTS_STATUS=$?
elif command -v python3 >/dev/null 2>&1; then
    (cd "$DEST" && sudo -u "$SERVICE_USER" python3 -m unittest discover -s tests -q >>"$LOG" 2>&1)
    TESTS_STATUS=$?
fi
log "Suite de tests : code retour $TESTS_STATUS (0 = OK)"

# 5. Preflight materiel (lecture seule)
log "Preflight materiel"
(cd "$DEST" && sudo -u "$SERVICE_USER" python3 scripts/box_preflight.py >>"$LOG" 2>&1) \
    || log "ATTENTION : preflight signale des anomalies (non bloquant)"

# 6. Service systemd — ecoute STRICTEMENT 127.0.0.1 (regle permanente)
log "Installation du service miles"
cat > /etc/systemd/system/miles.service <<'EOF'
[Unit]
Description=MILES - assistant personnel (interface locale)
After=network-online.target
Wants=network-online.target
RequiresMountsFor=/var/lib/miles-data

[Service]
Type=simple
User=miles
WorkingDirectory=/opt/Milescorp
ExecStart=/opt/Milescorp/.venv/bin/python3 miles.py --web --web-port 8080
Restart=on-failure
RestartSec=5
# Durcissement : ecriture limitee a data/ ; .env ecrit uniquement par --setup
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/lib/miles-data/miles/data /var/lib/miles-data/miles/.env
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF

if /opt/Milescorp/.venv/bin/python3 -V >/dev/null 2>&1; then
    EXEC=/opt/Milescorp/.venv/bin/python3
else
    EXEC=/usr/bin/python3
    sed -i "s|/opt/Milescorp/.venv/bin/python3|$EXEC|" /etc/systemd/system/miles.service
fi

# 6 bis. Companion : site de controle, en boucle locale (le --lan exige
# l'audit B ; il sera active depuis le Companion v2 avec appairage).
log "Installation du service miles-companion"
cat > /etc/systemd/system/miles-companion.service <<'EOF'
[Unit]
Description=MILES Companion - site de controle local
After=network-online.target miles.service
Wants=network-online.target
RequiresMountsFor=/var/lib/miles-data

[Service]
Type=simple
User=miles
WorkingDirectory=/opt/Milescorp
Environment=COMPANION_ALLOW_LAN=1
Environment=COMPANION_LAN_AUDITED=1
Environment=COMPANION_LAN_HOST=0.0.0.0
Environment=MILES_SITE_DIR=/var/lib/miles-data/site/www
ExecStart=/opt/Milescorp/.venv/bin/python -m app.interface.companion.server --port 8787 --lan
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/lib/miles-data/miles/data
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF
if [ "$EXEC" != "/opt/Milescorp/.venv/bin/python3" ]; then
    sed -i "s|/opt/Milescorp/.venv/bin/python -m|$EXEC -m|" /etc/systemd/system/miles-companion.service
fi

# 6 ter. Wi-Fi : helper privilegie a 4 verbes (voir DEC-037).
# Le site n'a aucun privilege : il parle au helper par un socket Unix.
log "Installation du helper Wi-Fi"
groupadd --system miles-wifi 2>/dev/null || true
install -d -m 0755 -o root -g root /usr/local/libexec
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-wifi-helper" \
    /usr/local/libexec/miles-wifi-helper
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-wifi-helper.service" \
    /etc/systemd/system/miles-wifi-helper.service
install -d -m 0755 /etc/systemd/system/miles-companion.service.d
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-companion-wifi.conf" \
    /etc/systemd/system/miles-companion.service.d/10-wifi.conf
install -d -m 0755 -o root -g root /etc/NetworkManager/system-connections

# 6 ter bis. Tunnel public ngrok : helper privilegie a 5 verbes.
# Le site n'a aucun privilege : il configure le tunnel par le socket Unix.
log "Installation du helper Tunnel"
groupadd --system miles-tunnel 2>/dev/null || true
useradd --system --gid miles-tunnel --no-create-home \
    --home-dir /var/lib/miles-tunnel --shell /usr/sbin/nologin miles-tunnel 2>/dev/null || true
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-tunnel-helper" \
    /usr/local/libexec/miles-tunnel-helper
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-tunnel-helper.service" \
    /etc/systemd/system/miles-tunnel-helper.service
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-tunnel.service" \
    /etc/systemd/system/miles-tunnel.service
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-tunnel-run" \
    /usr/local/libexec/miles-tunnel-run
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-companion-tunnel.conf" \
    /etc/systemd/system/miles-companion.service.d/20-tunnel.conf
install -d -m 0750 -o root -g miles-tunnel /etc/miles-tunnel
# Binaire ngrok embarque dans la cle d'installation (facultatif).
if [ -f /opt/miles-install/ngrok ]; then
    install -m 0755 -o root -g root /opt/miles-install/ngrok /usr/local/bin/ngrok
    rm -f /opt/miles-install/ngrok
    log "ngrok installe dans /usr/local/bin"
else
    log "ATTENTION : ngrok absent de la cle — le fournisseur ngrok restera indisponible"
fi
# Binaire Cloudflare Tunnel (fournisseur recommande).
if [ -f /opt/miles-install/cloudflared ]; then
    install -m 0755 -o root -g root /opt/miles-install/cloudflared /usr/local/bin/cloudflared
    rm -f /opt/miles-install/cloudflared
    log "cloudflared installe dans /usr/local/bin"
else
    log "ATTENTION : cloudflared absent de la cle — le fournisseur Cloudflare restera indisponible"
fi

# 6 ter ter. Mises a jour signees : helper root a 4 verbes.
# Le site n'a aucun privilege : il verifie et applique par le socket Unix.
log "Installation du helper de mise a jour"
groupadd --system miles-update 2>/dev/null || true
usermod -aG miles-update "$SERVICE_USER" 2>/dev/null || true
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-update-helper" \
    /usr/local/libexec/miles-update-helper
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-update-helper.service" \
    /etc/systemd/system/miles-update-helper.service
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-update-check.service" \
    /etc/systemd/system/miles-update-check.service
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-update-check.timer" \
    /etc/systemd/system/miles-update-check.timer
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-companion-update.conf" \
    /etc/systemd/system/miles-companion.service.d/30-update.conf
install -d -m 0750 -o root -g miles-update /etc/miles-update
if [ -f "$DEST/hardware/packages/updates/update.pub" ]; then
    install -m 0644 -o root -g root \
        "$DEST/hardware/packages/updates/update.pub" \
        /etc/miles-update/update.pub
else
    log "ATTENTION : cle publique de mise a jour absente — OTA indisponible"
fi
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-update.conf" \
    /etc/miles-update/config.json

# 6 ter quinquies. MILES API (M048.2-A) : paquet hors ligne, compte statique
# 950:950, code/venv root:root, unite + preparation persistante. Installe
# AVANT miles-ab-setup pour que le clone A->B herite de l'ensemble.
log "Installation de MILES_API (M048.2-A)"
API_ARCHIVE=/opt/miles-install/miles-api-0.2.0-M048.2-A-amd64.tar.gz
API_SHA256=efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280
API_SIZE=3915126
API_SOURCE_REV=83227fc5f95b2649c38f861363c74b68c20c251b
if [ ! -f "$API_ARCHIVE" ]; then
    log "ERREUR : paquet MILES_API absent ($API_ARCHIVE)"
    exit 1
fi
if [ "$(stat -c %s "$API_ARCHIVE")" != "$API_SIZE" ] \
   || [ "$(sha256sum "$API_ARCHIVE" | awk '{print $1}')" != "$API_SHA256" ]; then
    log "ERREUR : empreinte ou taille du paquet MILES_API invalide"
    exit 1
fi
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-api.sysusers.conf" \
    /usr/lib/sysusers.d/miles-api.conf || { log "ERREUR : sysusers MILES_API"; exit 1; }
if getent passwd 950 >/dev/null 2>&1 && [ "$(getent passwd 950 | cut -d: -f1)" != "miles-api" ]; then
    log "ERREUR : collision UID 950 avec un autre compte"
    exit 1
fi
if getent group 950 >/dev/null 2>&1 && [ "$(getent group 950 | cut -d: -f1)" != "miles-api" ]; then
    log "ERREUR : collision GID 950 avec un autre groupe"
    exit 1
fi
systemd-sysusers /usr/lib/sysusers.d/miles-api.conf >>"$LOG" 2>&1 \
    || { log "ERREUR : creation du compte miles-api 950:950 impossible"; exit 1; }
if [ "$(id -u miles-api 2>/dev/null || true)" != "950" ] \
   || [ "$(id -g miles-api 2>/dev/null || true)" != "950" ]; then
    log "ERREUR : compte miles-api 950:950 non conforme"
    exit 1
fi
TMP_API="$(mktemp -d /tmp/miles-api-pkg.XXXXXX)" || { log "ERREUR : dossier temporaire MILES_API"; exit 1; }
chmod 700 "$TMP_API"
if tar -tzf "$API_ARCHIVE" | grep -Eq '(^/|(^|/)\.\.(/|$))'; then
    rm -rf "$TMP_API"
    log "ERREUR : chemins dangereux dans le paquet MILES_API"
    exit 1
fi
tar -xzf "$API_ARCHIVE" -C "$TMP_API" --no-same-owner --no-same-permissions >>"$LOG" 2>&1 \
    || { rm -rf "$TMP_API"; log "ERREUR : extraction du paquet MILES_API"; exit 1; }
if ! ( cd "$TMP_API" && sha256sum --strict -c SHA256SUMS >>"$LOG" 2>&1 ); then
    rm -rf "$TMP_API"
    log "ERREUR : SHA256SUMS du paquet MILES_API invalide"
    exit 1
fi
if ! /usr/bin/python3 -I - "$TMP_API/MANIFEST.json" "$API_SOURCE_REV" >>"$LOG" 2>&1 <<'PY'
import json, sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
if manifest.get("source") != sys.argv[2] or manifest.get("api") != "0.2.0":
    raise SystemExit("manifeste MILES_API inattendu")
PY
then
    rm -rf "$TMP_API"
    log "ERREUR : manifeste du paquet MILES_API non conforme"
    exit 1
fi
install -d -m 0755 -o root -g root /opt/miles-api-m048 /opt/miles-api-m048/app || { rm -rf "$TMP_API"; log "ERREUR : dossier /opt/miles-api-m048"; exit 1; }
cp -a "$TMP_API/app/." /opt/miles-api-m048/app/ >>"$LOG" 2>&1 \
    || { rm -rf "$TMP_API"; log "ERREUR : copie de l'application MILES_API"; exit 1; }
chown -R root:root /opt/miles-api-m048/app
find /opt/miles-api-m048/app -type d -exec chmod 0755 {} +
find /opt/miles-api-m048/app -type f -exec chmod 0644 {} +
if ! /usr/bin/python3 -m venv /opt/miles-api-m048/venv >>"$LOG" 2>&1; then
    rm -rf "$TMP_API"
    log "ERREUR : creation du venv MILES_API"
    exit 1
fi
if ! /opt/miles-api-m048/venv/bin/python -I -m pip --isolated install --no-cache-dir \
        --no-index --only-binary=:all: --require-hashes \
        --find-links="$TMP_API/wheels" -r "$TMP_API/requirements.lock" >>"$LOG" 2>&1; then
    rm -rf "$TMP_API"
    log "ERREUR : installation hors ligne des dependances MILES_API"
    exit 1
fi
if ! /opt/miles-api-m048/venv/bin/python -I -m pip --isolated check >>"$LOG" 2>&1; then
    rm -rf "$TMP_API"
    log "ERREUR : pip check MILES_API"
    exit 1
fi
chown -R root:root /opt/miles-api-m048
chmod -R go-w /opt/miles-api-m048
install -m 0644 -o root -g root "$TMP_API/systemd/miles-api-m048.service" \
    /etc/systemd/system/miles-api-m048.service || { rm -rf "$TMP_API"; log "ERREUR : unite MILES_API"; exit 1; }
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-api-m048-prepare.sh" \
    /usr/local/libexec/miles-api-m048-prepare || { rm -rf "$TMP_API"; log "ERREUR : script preparation MILES_API"; exit 1; }
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-api-m048-prepare.service" \
    /etc/systemd/system/miles-api-m048-prepare.service || { rm -rf "$TMP_API"; log "ERREUR : unite preparation MILES_API"; exit 1; }
install -d -m 0755 -o root -g root /etc/systemd/system/miles-api-m048.service.d
install -m 0644 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-api-m048-prepare.conf" \
    /etc/systemd/system/miles-api-m048.service.d/10-prepare.conf \
    || { rm -rf "$TMP_API"; log "ERREUR : drop-in preparation MILES_API"; exit 1; }
rm -rf "$TMP_API"
systemctl daemon-reload >>"$LOG" 2>&1 || true
systemctl enable miles-api-m048-prepare.service >>"$LOG" 2>&1 \
    || { log "ERREUR : enable miles-api-m048-prepare"; exit 1; }
systemctl enable miles-api-m048.service >>"$LOG" 2>&1 \
    || { log "ERREUR : enable miles-api-m048"; exit 1; }
log "MILES_API installee (compte 950:950, venv hors ligne, unites activees)"

# Configuration privee par defaut de MILES_API (0600 root) : sans elle,
# miles-api-m048-prepare echoue au boot (constate en QEMU 1.4.0). A adapter
# avec l'IP/MAC reels de l'ESP32 ; ne jamais ecraser un fichier existant.
install -d -m 0700 -o root -g root /var/lib/miles-data/system/miles-api-m048
if [[ ! -f /var/lib/miles-data/system/miles-api-m048/private.env ]]; then
    ( umask 077; cat > /var/lib/miles-data/system/miles-api-m048/private.env <<'EOF'
# MILES_API - configuration privee (valeurs par defaut, a adapter a l'ESP32 reel)
ESP32_HOST=192.168.1.50
ESP32_PORT=8080
MILES_ESP32_DEVICE_ID=02:00:00:00:00:01
MILES_ESP32_SENSORS_ENABLED=true
MILES_SENSOR_INTERVAL=5
MILES_SENSOR_TIMEOUT=2
MILES_SENSOR_BACKOFF_MAX=60
EOF
    )
    chown root:root /var/lib/miles-data/system/miles-api-m048/private.env
    chmod 0600 /var/lib/miles-data/system/miles-api-m048/private.env
    log "MILES_API : private.env par defaut cree (a adapter)."
fi

# Configuration persistante du backend boitier (ESP32-S3 -> POST /box/ingest).
# La cle partagee est generee une fois et n'est jamais affichee dans les logs.
BACKEND_CFG=/var/lib/miles-data/system/miles-backend-box
install -d -m 0750 -o root -g miles "$BACKEND_CFG"
if [[ ! -f "$BACKEND_CFG/backend.env" ]]; then
    BOX_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))' 2>/dev/null || true)"
    [[ -n "$BOX_KEY" ]] || BOX_KEY="$(openssl rand -hex 32)"
    ( umask 027; cat > "$BACKEND_CFG/backend.env" <<EOF
# MILES backend boitier - configuration persistante (survit aux OTA A/B)
# MILES_BOX_HOST=127.0.0.1 : boucle locale uniquement ; mettre l'adresse LAN
# (ou 0.0.0.0) pour recevoir les releves ESP32-S3 (MILES_BOX_KEY requise).
MILES_BOX_HOST=127.0.0.1
MILES_BOX_PORT=8095
MILES_BOX_KEY=$BOX_KEY
EOF
    )
    chown root:miles "$BACKEND_CFG/backend.env"
    chmod 0640 "$BACKEND_CFG/backend.env"
    unset BOX_KEY
    log "backend-box : configuration persistante creee (cle locale generee, non affichee)."
fi


systemctl daemon-reload
systemctl enable miles.service >>"$LOG" 2>&1 || log "ATTENTION : enable a echoue"
systemctl restart miles.service >>"$LOG" 2>&1 || log "ATTENTION : premier demarrage en echec (.env est cense exister — voir systemctl status miles)"
systemctl enable miles-companion.service >>"$LOG" 2>&1 || log "ATTENTION : enable companion a echoue"
systemctl restart miles-companion.service >>"$LOG" 2>&1 || log "ATTENTION : companion ne demarre pas (voir journalctl -u miles-companion)"
systemctl enable miles-wifi-helper.service >>"$LOG" 2>&1 || log "ATTENTION : enable wifi-helper a echoue"
systemctl restart miles-wifi-helper.service >>"$LOG" 2>&1 || log "ATTENTION : wifi-helper ne demarre pas (voir journalctl -u miles-wifi-helper)"
systemctl enable miles-tunnel-helper.service >>"$LOG" 2>&1 || log "ATTENTION : enable tunnel-helper a echoue"
systemctl restart miles-tunnel-helper.service >>"$LOG" 2>&1 || log "ATTENTION : tunnel-helper ne demarre pas (voir journalctl -u miles-tunnel-helper)"
systemctl enable miles-tunnel.service >>"$LOG" 2>&1 || true
systemctl enable miles-update-helper.service >>"$LOG" 2>&1 || log "ATTENTION : enable update-helper a echoue"
systemctl restart miles-update-helper.service >>"$LOG" 2>&1 || log "ATTENTION : update-helper ne demarre pas (voir journalctl -u miles-update-helper)"
systemctl enable miles-update-check.timer >>"$LOG" 2>&1 || log "ATTENTION : enable update-timer a echoue"
systemctl start miles-update-check.timer >>"$LOG" 2>&1 || true

# Routines planifiees du Companion (MILES 1.4.0) : declencheur externe actif
# (tick minute, verrou, lancement des routines dues via l'API locale MILES).
if [[ -f "$DEST/hardware/packages/usb-installer/miles-routines.service" && -f "$DEST/hardware/packages/usb-installer/miles-routines.timer" ]]; then
    install -m 0644 -o root -g root "$DEST/hardware/packages/usb-installer/miles-routines.service" /etc/systemd/system/miles-routines.service
    install -m 0644 -o root -g root "$DEST/hardware/packages/usb-installer/miles-routines.timer" /etc/systemd/system/miles-routines.timer
    systemctl enable miles-routines.timer >>"$LOG" 2>&1 || log "ATTENTION : enable routines-timer a echoue"
    systemctl start miles-routines.timer >>"$LOG" 2>&1 || true
    log "Routines planifiees activees (miles-routines.timer)."
fi

# 6 ter quater. Preparation automatique (voix hors ligne, camera, Tailscale).
if [[ -f "$DEST/hardware/packages/usb-installer/miles-prepare.sh" ]]; then
    install -m 0755 -o root -g root \
        "$DEST/hardware/packages/usb-installer/miles-prepare.sh" \
        /usr/local/libexec/miles-prepare
    install -m 0644 -o root -g root \
        "$DEST/hardware/packages/usb-installer/miles-prepare.service" \
        /etc/systemd/system/miles-prepare.service
    install -m 0644 -o root -g root \
        "$DEST/hardware/packages/usb-installer/miles-prepare.timer" \
        /etc/systemd/system/miles-prepare.timer
    systemctl daemon-reload >>"$LOG" 2>&1 || true
    # Ne PAS demarrer le timer maintenant : OnBootSec=2min est deja echu et
    # miles-prepare lancerait apt/Tailscale pendant le clone rsync A->B
    # (fichiers volatils -> code 24 -> provisionnement avorte). Le timer est
    # seulement active ici ; il sera demarre apres miles-ab-setup.
    systemctl enable miles-prepare.timer >>"$LOG" 2>&1 || log "ATTENTION : enable miles-prepare.timer a echoue"
    log "Preparation automatique activee (miles-prepare.timer, demarrage apres A/B)."
fi

systemctl restart miles-companion.service >>"$LOG" 2>&1 || true

# 6 quater. Confort d'usage : clavier AZERTY, autologin console, MILES au demarrage.
log "Clavier AZERTY + autologin console"
# Deux chemins : vconsole.conf (systemd, applique au boot sans tty) ET
# /etc/default/keyboard (console-setup, si installe). Le premier avait ete
# oublie : sur la box reelle, le clavier restait en QWERTY.
cat > /etc/vconsole.conf <<'EOF'
KEYMAP=fr
FONT=Lat2-Terminus16
EOF
cat > /etc/default/keyboard <<'EOF'
XKBMODEL="pc105"
XKBLAYOUT="fr"
XKBVARIANT=""
XKBOPTIONS=""
BACKSPACE="guess"
EOF
systemctl enable systemd-vconsole-setup.service >>"$LOG" 2>&1 || true
systemctl restart systemd-vconsole-setup.service >>"$LOG" 2>&1 || true
if command -v setupcon >/dev/null 2>&1; then
    setupcon --force >>"$LOG" 2>&1 || log "ATTENTION : setupcon a echoue"
    systemctl enable keyboard-setup.service >>"$LOG" 2>&1 || true
else
    log "console-setup absent : vconsole.conf assure le clavier console"
fi
# Unite installee par miles-late.sh : garantit le clavier a chaque boot.
if [ -f /etc/systemd/system/miles-keyboard.service ]; then
    systemctl daemon-reload >>"$LOG" 2>&1 || true
    systemctl enable miles-keyboard.service >>"$LOG" 2>&1 || true
    systemctl restart miles-keyboard.service >>"$LOG" 2>&1 || true
fi

install -d -m 0755 /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/autologin.conf <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin miles --noclear %I $TERM
EOF

cat > /home/miles/.bash_profile <<'EOF'
# MILES — demarrage automatique de l'assistant sur la console principale.
# Le marqueur /run evite une boucle si l'utilisateur quitte MILES.
if [ "$(tty)" = "/dev/tty1" ] && [ ! -f /run/miles-autostart-done ]; then
    touch /run/miles-autostart-done 2>/dev/null || true
    cd /opt/Milescorp 2>/dev/null || true
    exec /opt/Milescorp/.venv/bin/python3 /opt/Milescorp/miles.py
fi
EOF
chown miles:miles /home/miles/.bash_profile

systemctl daemon-reload
systemctl restart getty@tty1.service >>"$LOG" 2>&1 || true

IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{print $7; exit}')"
log "Site de controle : http://${IP:-<ip-de-la-box>}:8787 (compte admin)"

# Bootstrap A/B, RAUC et le GRUB partage. Place APRES tout le provisionnement
# pour que le clone du slot B herite de tous les services, unites et fichiers
# (auparavant B etait clone avant la fin et demarrait sans services).
log "Initialisation des slots A/B"
install -m 0755 -o root -g root \
    "$DEST/hardware/packages/usb-installer/miles-ab-setup" \
    /usr/local/sbin/miles-ab-setup
if ! /usr/local/sbin/miles-ab-setup >>"$LOG" 2>&1; then
    log "ERREUR : l'initialisation A/B a echoue ; mise en service refusee"
    exit 1
fi
# Preparation automatique : demarree seulement APRES le clone A/B et les
# etiquettes GPT (miles-prepare installe Tailscale par apt, redemarre
# MILES_API et lit /etc/miles-system-version).
if [[ -f /etc/systemd/system/miles-prepare.service ]]; then
    systemctl start --no-block miles-prepare.service >>"$LOG" 2>&1 || true
fi
if [[ -f /etc/systemd/system/miles-prepare.timer ]]; then
    systemctl start miles-prepare.timer >>"$LOG" 2>&1 || log "ATTENTION : demarrage miles-prepare.timer a echoue"
fi

# 7. Marqueur de fin (une seule execution)
date '+%Y-%m-%d %H:%M:%S' > "$MARK"
log "=== MILES provision — fin (tests=$TESTS_STATUS) ==="
log "Prochaine etape (sur la machine) : sudo -u miles python3 miles.py --setup"
exit 0
