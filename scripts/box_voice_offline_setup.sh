#!/bin/bash
# Installe la voix 100 % hors ligne sur la box MILES.
# - Vosk (reconnaissance vocale francaise) + Piper (synthese vocale francaise)
# - venv et modeles dans /var/lib/miles-data/miles/voice (partition persistante,
#   appartient a l'utilisateur miles : aucune elevation root necessaire)
# Aucun redemarrage de la box ; redemarrer miles-companion a la fin si demande.
set -euo pipefail

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    VOICE_DIR="/var/lib/miles-data/miles/voice"
else
    VOICE_DIR="/var/lib/miles-data/miles/voice"
fi
VOICE_DIR="${MILES_VOICE_DIR:-$VOICE_DIR}"
VENV="$VOICE_DIR/venv"
MODELS="$VOICE_DIR/models"
VOSK_MODEL="$MODELS/vosk-fr"
PIPER_DIR="$MODELS/piper"
PIPER_MODEL="$PIPER_DIR/fr_FR-siwis-medium.onnx"
VOSK_URL="https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip"
PIPER_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx"
SMOKE=0
for arg in "$@"; do
    case "$arg" in
        --smoke-test) SMOKE=1 ;;
        -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
        *) echo "Option inconnue : $arg" >&2; exit 2 ;;
    esac
done

if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
fi
CODENAME="${VERSION_CODENAME:-trixie}"
case "$CODENAME" in
    bookworm|trixie) ;;
    *) echo "Distribution Debian non prise en charge : ${CODENAME}" >&2; exit 1 ;;
esac

command -v curl >/dev/null 2>&1 || { echo "curl absent" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 absent" >&2; exit 1; }
python3 -c "import venv, zipfile" >/dev/null 2>&1 || {
    echo "python3-venv/zipfile requis (sudo apt-get install -y python3-venv)" >&2
    exit 1
}

install -d -m 0750 "$VOICE_DIR" "$MODELS" "$PIPER_DIR" 2>/dev/null || {
    install -d -m 0755 "$VOICE_DIR"
    install -d -m 0755 "$MODELS" "$PIPER_DIR"
}
TMP="$(mktemp -d /tmp/miles-voice-setup.XXXXXX)"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

if [[ ! -x "$VENV/bin/python" ]]; then
    echo "Creation du venv voix : $VENV"
    /usr/bin/python3 -m venv "$VENV"
fi
echo "Installation de vosk==0.3.45 et piper-tts==1.9.2..."
"$VENV/bin/pip" install --quiet --disable-pip-version-check --no-cache-dir \
    "vosk==0.3.45" "piper-tts==1.9.2"

if [[ ! -d "$VOSK_MODEL/conf" ]]; then
    echo "Telechargement du modele Vosk francais (environ 42 Mo)..."
    curl -fSL --retry 3 --connect-timeout 20 "$VOSK_URL" -o "$TMP/vosk.zip"
    python3 -m zipfile -e "$TMP/vosk.zip" "$TMP/vosk"
    rm -rf "$VOSK_MODEL"
    if [[ -d "$TMP/vosk/vosk-model-small-fr-0.22" ]]; then
        mv "$TMP/vosk/vosk-model-small-fr-0.22" "$VOSK_MODEL"
    else
        FIRST="$(find "$TMP/vosk" -mindepth 1 -maxdepth 1 -type d | head -n1)"
        [[ -n "$FIRST" ]] || { echo "Archive Vosk inattendue" >&2; exit 1; }
        mv "$FIRST" "$VOSK_MODEL"
    fi
else
    echo "Modele Vosk deja present."
fi

if [[ ! -f "$PIPER_MODEL" || ! -f "$PIPER_MODEL.json" ]]; then
    echo "Telechargement de la voix Piper francaise (environ 63 Mo)..."
    curl -fSL --retry 3 --connect-timeout 20 "${PIPER_BASE}" -o "$TMP/voice.onnx"
    curl -fSL --retry 3 --connect-timeout 20 "${PIPER_BASE}.json" -o "$TMP/voice.onnx.json"
    install -m 0644 "$TMP/voice.onnx" "$PIPER_MODEL"
    install -m 0644 "$TMP/voice.onnx.json" "$PIPER_MODEL.json"
else
    echo "Voix Piper deja presente."
fi

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    chown -R root:miles "$VOICE_DIR" 2>/dev/null || chown -R root:root "$VOICE_DIR"
    chmod -R u=rwX,g=rX,o= "$VOICE_DIR"
else
    chmod -R u=rwX,g=rX,o= "$VOICE_DIR" 2>/dev/null || true
fi

if [[ "$SMOKE" -eq 1 ]]; then
    echo "Test de synthese vocale..."
    printf 'Bonjour, je suis MILES.' | "$VENV/bin/piper" -m "$PIPER_MODEL" -f "$TMP/smoke.wav" >/dev/null 2>&1
    [[ -s "$TMP/smoke.wav" ]] || { echo "Echec synthese Piper" >&2; exit 1; }
    echo "Test de transcription vocale..."
    "$VENV/bin/python" /opt/Milescorp/app/voice/vosk_transcribe.py --model "$VOSK_MODEL" "$TMP/smoke.wav" | tail -n 1
fi

echo "Voix hors ligne installee :"
echo "  Vosk  : $VOSK_MODEL"
echo "  Piper : $PIPER_MODEL"
echo "  venv  : $VENV"
echo "Redemarrez miles-companion pour activer les routes vocales (ou utilisez le bouton Forcer MAJ / SSH)."
