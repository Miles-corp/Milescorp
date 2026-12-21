#!/bin/bash
# MILES - correctif de preparation de la box avant la nouvelle version.
# Peut etre lance en miles (actions utilisateur) ou en root (actions completes).
# - verifie/installe la voix hors ligne et le moteur camera (idempotent)
# - en root : Tailscale (paquet, operateur miles, serve 8787), redemarrage
#   des services et verification /healthz
# - en miles : redemarre les services via le controleur A/B (sans sudo) et
#   verifie /healthz ; indique les actions root restantes (faites par
#   miles-prepare.service dans la nouvelle version).
set -uo pipefail

DATA=/var/lib/miles-data/miles
VOICE="$DATA/voice"
CAMERA="$DATA/camera"
VERSION="$(cat /etc/miles-system-version 2>/dev/null || echo inconnue)"
LOG="/tmp/miles-prepare-manuel.log"
log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

ROOT=0
[[ "${EUID:-$(id -u)}" -eq 0 ]] && ROOT=1

has_network() {
    curl -fsS --max-time 10 -o /dev/null https://pypi.org/simple/ 2>/dev/null || \
    curl -fsS --max-time 10 -o /dev/null https://github.com 2>/dev/null
}

log "=== Preparation box MILES ($VERSION) — mode $([[ $ROOT -eq 1 ]] && echo root || echo miles) ==="
if [[ $ROOT -eq 1 ]]; then
    install -d -o miles -g miles -m 0750 "$DATA" "$VOICE" "$CAMERA" "$DATA/data"
fi

# 1. Moteur camera
if [[ ! -x "$CAMERA/venv/bin/python" ]]; then
    if has_network; then
        log "Installation moteur camera..."
        mkdir -p "$CAMERA"
        /usr/bin/python3 -m venv "$CAMERA/venv" >>"$LOG" 2>&1 && \
            "$CAMERA/venv/bin/pip" install --quiet --disable-pip-version-check --no-cache-dir \
                opencv-python-headless imageio-ffmpeg >>"$LOG" 2>&1 \
            && log "Moteur camera installe." || log "ATTENTION : moteur camera en echec."
    else
        log "ATTENTION : reseau indisponible pour le moteur camera."
    fi
else
    log "Moteur camera deja present."
fi

# 2. Voix hors ligne
if [[ ! -d "$VOICE/models/vosk-fr/conf" || ! -f "$VOICE/models/piper/fr_FR-siwis-medium.onnx" ]]; then
    if [[ -f /opt/Milescorp/scripts/box_voice_offline_setup.sh ]] && has_network; then
        log "Installation voix hors ligne..."
        bash /opt/Milescorp/scripts/box_voice_offline_setup.sh >>"$LOG" 2>&1 \
            && log "Voix hors ligne installee." || log "ATTENTION : voix en echec."
    else
        log "ATTENTION : reseau ou script voix indisponible."
    fi
else
    log "Voix hors ligne deja presente."
fi

# 3. Tailscale (root uniquement)
if [[ $ROOT -eq 1 ]]; then
    if ! command -v tailscale >/dev/null 2>&1 && has_network && [[ -r /etc/os-release ]]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        CODENAME="${VERSION_CODENAME:-trixie}"
        case "$CODENAME" in
            bookworm|trixie)
                log "Installation de Tailscale ($CODENAME)..."
                install -d -m 0755 /usr/share/keyrings
                curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg >>"$LOG" 2>&1 || true
                curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list >>"$LOG" 2>&1 || true
                apt-get update >>"$LOG" 2>&1 || true
                DEBIAN_FRONTEND=noninteractive apt-get install -y tailscale >>"$LOG" 2>&1 || true
                ;;
        esac
    fi
    if command -v tailscale >/dev/null 2>&1; then
        systemctl enable --now tailscaled >>"$LOG" 2>&1 || true
        tailscale set --operator=miles >>"$LOG" 2>&1 || true
        if tailscale status >/dev/null 2>&1; then
            tailscale serve --bg 8787 >>"$LOG" 2>&1 && log "Tailscale serve 8787 actif." || log "Note : tailscale serve non configure (Serve/HTTPS console Tailscale)."
        else
            log "Tailscale non connecte : lancer 'sudo tailscale up --hostname miles-box'."
        fi
    fi
    systemctl restart miles-companion.service >>"$LOG" 2>&1 || true
    sleep 2
else
    log "Mode miles : Tailscale serve/operateur necessite root (sera applique automatiquement par miles-prepare.service dans la nouvelle version)."
    TOKEN_FILE=/etc/miles-ab-update/control.token
    if [[ -r "$TOKEN_FILE" ]]; then
        TOKEN="$(cat "$TOKEN_FILE")"
        curl -fsS --max-time 10 -X POST \
            -H "Content-Type: application/json" \
            -H "X-Miles-Box-Control: $TOKEN" \
            -d '{"action":"restart_services"}' \
            http://127.0.0.1:8787/api/companion/box/action >/dev/null 2>&1 \
            && log "Redemarrage des services demande via le controleur." || log "Note : redemarrage controleur non confirme."
        unset TOKEN
        sleep 5
    else
        log "Jeton de controle illisible : redemarrage des services non demande."
    fi
fi

if curl -fsS --max-time 8 http://127.0.0.1:8787/healthz >/dev/null 2>&1; then
    log "Companion /healthz OK"
else
    log "ATTENTION : Companion /healthz indisponible"
fi
if [[ -x "$CAMERA/venv/bin/python" && -d "$VOICE/models/vosk-fr/conf" ]]; then
    log "Voix et camera pretes sur la box."
fi
log "=== Preparation terminee ==="
