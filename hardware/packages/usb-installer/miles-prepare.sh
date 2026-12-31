#!/bin/bash
# MILES - preparation automatique de la box (oneshot root, idempotent).
# Prepare voix hors ligne, moteur camera, Tailscale (operateur + serve) et
# verifie les services. Reessaye via miles-prepare.timer tant que le marqueur
# de la version courante n'existe pas (reseau tardif au premier boot).
set -uo pipefail

LOG=/var/log/miles-prepare.log
DATA=/var/lib/miles-data/miles
VOICE="$DATA/voice"
CAMERA="$DATA/camera"
MILES_VERSION="$(tr -d '\r\n' < /etc/miles-system-version 2>/dev/null || echo inconnue)"
MARK="/var/lib/miles-data/system/miles-prepare-$MILES_VERSION.done"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

if [[ -f "$MARK" ]]; then
    exit 0
fi
if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    log "ERREUR : miles-prepare doit etre execute en root"
    exit 1
fi

log "=== MILES prepare $MILES_VERSION — debut ==="
install -d -o miles -g miles -m 0750 "$DATA" "$VOICE" "$CAMERA" "$DATA/data"
FAILED=0

# 0 bis. MILES_API : si la configuration privee manque (mise a jour depuis une
# version qui ne la creait pas), en creer une valide (0600 root) pour que
# miles-api-m048-prepare ne echoue plus au boot. Ne jamais ecraser l'existant.
API_CFG=/var/lib/miles-data/system/miles-api-m048
if [[ -d /var/lib/miles-data/system ]]; then
    install -d -m 0700 -o root -g root "$API_CFG"
    if [[ ! -f "$API_CFG/private.env" ]]; then
        ( umask 077; cat > "$API_CFG/private.env" <<'EOF'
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
        chown root:root "$API_CFG/private.env"
        chmod 0600 "$API_CFG/private.env"
        log "MILES_API : private.env par defaut cree (a adapter a l'ESP32 reel)."
    fi
    if [[ -f /etc/systemd/system/miles-api-m048-prepare.service ]]; then
        systemctl restart miles-api-m048-prepare.service >>"$LOG" 2>&1 || log "Note : redemarrage miles-api-m048-prepare en echec."
        systemctl restart miles-api-m048.service >>"$LOG" 2>&1 || log "Note : redemarrage miles-api-m048 en echec."
    fi
fi

# 0. Volumes persistants IA / site / médias (créés par le preseed ; on garantit
#    les sous-dossiers et les liens de service). Le site public est resynchronisé
#    depuis le build du slot vers MILES_SITE ; les modèles Ollama sont déplacés
#    vers MILES_AI via OLLAMA_MODELS sans perdre un modèle déjà téléchargé.
ROOT_DATA=/var/lib/miles-data
install -d -o root -g root -m 0755 "$ROOT_DATA/site" "$ROOT_DATA/site/www"
if [[ -d /opt/Milescorp/app/interface/companion/dist ]]; then
    rsync -a --delete /opt/Milescorp/app/interface/companion/dist/ "$ROOT_DATA/site/www/" >>"$LOG" 2>&1 \
        || log "ATTENTION : synchronisation du site vers MILES_SITE en echec."
fi
install -d -o root -g root -m 0755 "$ROOT_DATA/ai"
install -d -o root -g root -m 0750 "$ROOT_DATA/ai/ollama" "$ROOT_DATA/ai/ollama/models"
install -d -o miles -g miles -m 0750 "$ROOT_DATA/media" "$ROOT_DATA/media/video" \
    "$ROOT_DATA/media/photo" "$ROOT_DATA/media/audio" "$ROOT_DATA/media/tmp"
# Dossiers IA : propriété du compte ollama s'il existe (installation manuelle
# ou paquet), sinon root. Le service ollama est pointé vers MILES_AI.
if id ollama >/dev/null 2>&1; then
    chown -R ollama:ollama "$ROOT_DATA/ai/ollama"
fi

has_network() {
    curl -fsS --max-time 10 -o /dev/null https://pypi.org/simple/ 2>/dev/null || \
    curl -fsS --max-time 10 -o /dev/null https://github.com 2>/dev/null
}

# 0 ter. IA locale (Ollama + modele) : sans elle, le fournisseur local par
# defaut repond "indisponible" et Companion n'a aucun fournisseur sans cle API.
# Le binaire et le modele sont installes une fois ; le modele vit dans le
# volume persistant MILES_AI (survit aux mises a jour A/B).
if ! command -v ollama >/dev/null 2>&1; then
    if has_network; then
        log "Installation d'Ollama (IA locale)..."
        if curl -fsSL https://ollama.com/install.sh | sh >>"$LOG" 2>&1; then
            log "Ollama installe."
        else
            log "ATTENTION : installation d'Ollama en echec (nouvel essai au prochain timer)."
            FAILED=1
        fi
    else
        log "ATTENTION : reseau indisponible pour installer Ollama."
        FAILED=1
    fi
else
    log "Ollama deja present."
fi
if command -v ollama >/dev/null 2>&1 && command -v systemctl >/dev/null 2>&1; then
    OLLAMA_BIN="$(command -v ollama)"
    OLLAMA_DEFAULT_MODELS=/usr/share/ollama/.ollama/models
    if [[ -d "$OLLAMA_DEFAULT_MODELS" ]] \
       && find "$OLLAMA_DEFAULT_MODELS" -mindepth 1 -print -quit 2>/dev/null | grep -q . \
       && ! find "$ROOT_DATA/ai/ollama/models" -mindepth 1 -print -quit 2>/dev/null | grep -q .; then
        log "Migration des modeles Ollama vers MILES_AI..."
        rsync -aHAX --numeric-ids "$OLLAMA_DEFAULT_MODELS/" "$ROOT_DATA/ai/ollama/models/" >>"$LOG" 2>&1 || true
    fi
    id ollama >/dev/null 2>&1 && chown -R ollama:ollama "$ROOT_DATA/ai/ollama"
    install -d -m 0755 /etc/systemd/system/ollama.service.d
    cat > /etc/systemd/system/ollama.service.d/10-miles-persistence.conf <<'OLLAMA_PERSIST'
[Service]
Environment="OLLAMA_MODELS=/var/lib/miles-data/ai/ollama/models"
Environment="OLLAMA_HOST=127.0.0.1:11434"
Environment="OLLAMA_MAX_LOADED_MODELS=1"
Environment="OLLAMA_NUM_PARALLEL=1"
Environment="OLLAMA_KEEP_ALIVE=2m"
OLLAMA_PERSIST
    chmod 0644 /etc/systemd/system/ollama.service.d/10-miles-persistence.conf
    systemctl daemon-reload >>"$LOG" 2>&1 || true
    systemctl enable ollama.service >>"$LOG" 2>&1 || true
    systemctl restart ollama.service >>"$LOG" 2>&1 || log "ATTENTION : redemarrage ollama.service en echec."
    OLLAMA_READY=0
    for _ in $(seq 1 30); do
        if curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
            OLLAMA_READY=1
            break
        fi
        sleep 1
    done
    if [[ "$OLLAMA_READY" -eq 1 ]]; then
        LOCAL_MODEL="$(python3 -c 'import pathlib,sys
p=pathlib.Path(sys.argv[1])
try:
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("MILES_LOCAL_MODEL="):
            print(line.split("=",1)[1].strip().strip("\"\x27"))
except OSError:
    pass' "$DATA/.env" 2>/dev/null | tail -n1)"
        LOCAL_MODEL="${LOCAL_MODEL:-qwen2.5:3b}"
        if curl -fsS --max-time 5 http://127.0.0.1:11434/api/tags 2>/dev/null \
           | python3 -c 'import json,sys
want=sys.argv[1]
names=[str(m.get("name") or "") for m in (json.load(sys.stdin).get("models") or [])]
sys.exit(0 if want in names or (want+":latest") in names else 1)' "$LOCAL_MODEL"; then
            log "Modele local deja present : $LOCAL_MODEL."
        elif has_network; then
            log "Telechargement du modele local $LOCAL_MODEL (patience)..."
            if runuser -u ollama -- "$OLLAMA_BIN" pull "$LOCAL_MODEL" >>"$LOG" 2>&1; then
                log "Modele local pret : $LOCAL_MODEL."
            else
                log "ATTENTION : telechargement du modele local en echec (nouvel essai au prochain timer)."
                FAILED=1
            fi
        else
            log "ATTENTION : reseau indisponible pour telecharger le modele local."
            FAILED=1
        fi
    else
        log "ATTENTION : API Ollama locale injoignable apres demarrage."
        FAILED=1
    fi
fi

# 1. Moteur camera (OpenCV + ffmpeg embarque) dans le venv persistant miles.
if [[ ! -x "$CAMERA/venv/bin/python" ]]; then
    if has_network; then
        log "Installation du moteur camera (opencv-python-headless, imageio-ffmpeg)..."
        if runuser -u miles -- /usr/bin/python3 -m venv "$CAMERA/venv" >>"$LOG" 2>&1 \
           && runuser -u miles -- "$CAMERA/venv/bin/pip" install --quiet --disable-pip-version-check --no-cache-dir \
                opencv-python-headless imageio-ffmpeg >>"$LOG" 2>&1; then
            log "Moteur camera installe."
        else
            log "ATTENTION : installation du moteur camera en echec (nouvel essai au prochain timer)."
            FAILED=1
        fi
    else
        log "ATTENTION : reseau indisponible pour le moteur camera."
        FAILED=1
    fi
else
    log "Moteur camera deja present."
fi

# 2. Voix hors ligne (Vosk + Piper) via le script utilisateur miles.
if [[ ! -d "$VOICE/models/vosk-fr/conf" || ! -f "$VOICE/models/piper/fr_FR-siwis-medium.onnx" ]]; then
    if [[ -f /opt/Milescorp/scripts/box_voice_offline_setup.sh ]] && has_network; then
        log "Installation de la voix hors ligne (Vosk + Piper)..."
        if runuser -u miles -- bash /opt/Milescorp/scripts/box_voice_offline_setup.sh >>"$LOG" 2>&1; then
            log "Voix hors ligne installee."
        else
            log "ATTENTION : installation de la voix en echec (nouvel essai au prochain timer)."
            FAILED=1
        fi
    else
        log "ATTENTION : reseau ou script voix indisponible."
        FAILED=1
    fi
else
    log "Voix hors ligne deja presente."
fi

# 3. Tailscale : installation du paquet si absent, operateur miles et serve prive.
if ! command -v tailscale >/dev/null 2>&1; then
    if has_network && [[ -r /etc/os-release ]]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        CODENAME="${VERSION_CODENAME:-trixie}"
        case "$CODENAME" in
            bookworm|trixie)
                log "Installation de Tailscale (depot officiel Debian $CODENAME)..."
                install -d -m 0755 /usr/share/keyrings
                curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.noarmor.gpg" \
                    -o /usr/share/keyrings/tailscale-archive-keyring.gpg >>"$LOG" 2>&1 || true
                curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.tailscale-keyring.list" \
                    -o /etc/apt/sources.list.d/tailscale.list >>"$LOG" 2>&1 || true
                chmod 0644 /usr/share/keyrings/tailscale-archive-keyring.gpg /etc/apt/sources.list.d/tailscale.list 2>/dev/null || true
                apt-get update >>"$LOG" 2>&1 || true
                DEBIAN_FRONTEND=noninteractive apt-get install -y tailscale >>"$LOG" 2>&1 || log "ATTENTION : installation tailscale en echec"
                ;;
            *)
                log "Distribution $CODENAME non prise en charge pour Tailscale."
                ;;
        esac
    else
        log "Reseau indisponible : Tailscale non installe."
    fi
fi
if command -v tailscale >/dev/null 2>&1; then
    # Etat persistant dans MILES_DATA : survit aux redemarrages, bascules A/B
    # et mises a jour (sinon /var/lib/tailscale est dans le rootfs du slot).
    # /!\ pas de lien symbolique pour /var/lib/tailscale : l'unite Debian a
    # StateDirectory=tailscale et echoue (238/STATE_DIRECTORY) si c'est un lien.
    # On redirige --state vers MILES_DATA via un drop-in systemd.
    TS_PERSIST="/var/lib/miles-data/system/tailscale"
    TS_DROPIN_DIR="/etc/systemd/system/tailscaled.service.d"
    TS_DROPIN="$TS_DROPIN_DIR/10-miles-persist.conf"
    install -d -o root -g root -m 0700 "$TS_PERSIST"
    if [[ -d /var/lib/tailscale && ! -L /var/lib/tailscale && -f /var/lib/tailscale/tailscaled.state && ! -f "$TS_PERSIST/tailscaled.state" ]]; then
        cp -a /var/lib/tailscale/. "$TS_PERSIST/" 2>/dev/null || true
    fi
    if [[ -L /var/lib/tailscale ]]; then
        rm -f /var/lib/tailscale
    fi
    install -d -o root -g root -m 0700 /var/lib/tailscale
    install -d -o root -g root -m 0755 "$TS_DROPIN_DIR"
    cat > "$TS_DROPIN" <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/tailscaled --state=/var/lib/miles-data/system/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --port=${PORT} $FLAGS
EOF
    chmod 0644 "$TS_DROPIN"
    systemctl daemon-reload >>"$LOG" 2>&1 || true
    systemctl enable tailscaled >>"$LOG" 2>&1 || true
    systemctl restart tailscaled >>"$LOG" 2>&1 || true
    sleep 2
    tailscale set --operator=miles >>"$LOG" 2>&1 || log "Note : tailscale set --operator a echoue (tailscaled pas pret ?)"
    TS_STATE="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print((json.load(sys.stdin).get("BackendState") or ""))' 2>/dev/null || true)"
    # Reconnexion automatique optionnelle sur une install neuve : cle d'auth
    # racine-only laissee dans MILES_DATA (jamais dans le rootfs ni les logs).
    if [[ "$TS_STATE" != "Running" && -r "$TS_PERSIST/authkey" ]]; then
        log "Connexion Tailscale automatique (cle persistante)..."
        tailscale up --auth-key="file:$TS_PERSIST/authkey" --hostname=miles-box --operator=miles >>"$LOG" 2>&1 || log "ATTENTION : tailscale up automatique en echec."
        TS_STATE="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print((json.load(sys.stdin).get("BackendState") or ""))' 2>/dev/null || true)"
    fi
    if [[ "$TS_STATE" == "Running" ]]; then
        if tailscale serve --bg 8787 >>"$LOG" 2>&1; then
            log "Tailscale connecte (etat persistant) ; serve 8787 actif (HTTPS prive tailnet)."
        else
            log "Note : tailscale serve non configure (Serve/HTTPS a activer dans la console Tailscale)."
        fi
    else
        log "Tailscale installe, etat=$TS_STATE : lancer une fois 'sudo tailscale up --hostname miles-box' puis autoriser (l'etat sera conserve dans MILES_DATA)."
    fi
fi

# 4. Redemarrage Companion si les moteurs viennent d'etre installes.
if [[ "$FAILED" -eq 0 ]]; then
    systemctl restart miles-companion.service >>"$LOG" 2>&1 || log "ATTENTION : redemarrage companion en echec"
    sleep 2
    if curl -fsS --max-time 8 http://127.0.0.1:8787/healthz >/dev/null 2>&1; then
        log "Companion /healthz OK"
    else
        log "ATTENTION : Companion /healthz indisponible"
        FAILED=1
    fi
fi

if [[ "$FAILED" -eq 0 ]]; then
    date -Is > "$MARK"
    chmod 0644 "$MARK"
    log "=== MILES prepare $MILES_VERSION — termine (OK) ==="
    exit 0
fi
log "=== MILES prepare $MILES_VERSION — incomplet, nouvel essai via miles-prepare.timer ==="
exit 1
