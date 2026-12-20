#!/bin/bash
# Installe et connecte Tailscale sur la box MILES (acces prive de confiance,
# aucune exposition publique : pas de Funnel, pas de redirection de port).
#
# Usage :
#   sudo bash scripts/box_tailscale_setup.sh [--hostname miles-box] [--key-file /chemin/cle]
#
# La cle d'authentification Tailscale (tskey-...) est lue depuis un fichier
# racine-only ou saisie en mode masque, ecrite dans un fichier temporaire 0600
# puis supprimee : elle n'apparait jamais dans les arguments des processus.
set -euo pipefail

HOSTNAME_TS="miles-box"
KEY_FILE=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --hostname)
            [[ $# -ge 2 ]] || { echo "--hostname attend une valeur" >&2; exit 2; }
            HOSTNAME_TS="$2"
            shift 2
            ;;
        --key-file)
            [[ $# -ge 2 ]] || { echo "--key-file attend un chemin" >&2; exit 2; }
            KEY_FILE="$2"
            shift 2
            ;;
        -h|--help)
            sed -n '2,12p' "$0"
            exit 0
            ;;
        *)
            echo "Option inconnue : $1" >&2
            exit 2
            ;;
    esac
done

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    echo "A executer en root : sudo bash $0" >&2
    exit 1
fi

if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
fi
CODENAME="${VERSION_CODENAME:-trixie}"
case "$CODENAME" in
    bookworm|trixie) ;;
    *)
        echo "Distribution Debian non prise en charge par ce script : ${CODENAME}." >&2
        echo "Voir https://tailscale.com/kb/1187/install (Debian)." >&2
        exit 1
        ;;
esac

if ! command -v tailscale >/dev/null 2>&1; then
    echo "Installation de Tailscale depuis le depot officiel Debian (${CODENAME})..."
    command -v curl >/dev/null 2>&1 || { echo "curl absent" >&2; exit 1; }
    install -d -m 0755 /usr/share/keyrings
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.noarmor.gpg" \
        -o /usr/share/keyrings/tailscale-archive-keyring.gpg
    chmod 0644 /usr/share/keyrings/tailscale-archive-keyring.gpg
    curl -fsSL "https://pkgs.tailscale.com/stable/debian/${CODENAME}.tailscale-keyring.list" \
        -o /etc/apt/sources.list.d/tailscale.list
    chmod 0644 /etc/apt/sources.list.d/tailscale.list
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y tailscale
fi

systemctl enable --now tailscaled

TMP_KEY=""
cleanup() {
    if [[ -n "$TMP_KEY" && -f "$TMP_KEY" ]]; then
        shred -u "$TMP_KEY" 2>/dev/null || rm -f "$TMP_KEY"
    fi
}
trap cleanup EXIT

KEY=""
if [[ -n "$KEY_FILE" ]]; then
    [[ -r "$KEY_FILE" ]] || { echo "Cle illisible : $KEY_FILE" >&2; exit 1; }
    KEY="$(tr -d '[:space:]' < "$KEY_FILE")"
elif [[ -t 0 ]]; then
    read -r -s -p "Cle d'authentification Tailscale (tskey-..., saisie masquee) : " KEY
    echo
else
    IFS= read -r KEY || true
fi
KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"

if [[ -z "$KEY" ]]; then
    if tailscale status >/dev/null 2>&1; then
        echo "Tailscale deja connecte sur cette box."
    else
        echo "Cle d'authentification requise (console Tailscale > Settings > Keys)." >&2
        exit 1
    fi
else
    if [[ ! "$KEY" =~ ^tskey-[A-Za-z0-9_-]+$ ]]; then
        echo "Format de cle invalide (attendu tskey-...)." >&2
        exit 1
    fi
    TMP_KEY="$(mktemp /dev/shm/miles-tskey.XXXXXX 2>/dev/null || mktemp /tmp/miles-tskey.XXXXXX)"
    chmod 0600 "$TMP_KEY"
    printf '%s\n' "$KEY" > "$TMP_KEY"
    unset KEY
    # SSH standard par cle reste servi par sshd sur l'interface tailscale0
    # (pas de Tailscale SSH pour ne pas entrer en conflit avec authorized_keys).
    tailscale up --auth-key="file:$TMP_KEY" --hostname="$HOSTNAME_TS"
    cleanup
    TMP_KEY=""
    if [[ -n "$KEY_FILE" ]]; then
        shred -u "$KEY_FILE" 2>/dev/null || rm -f "$KEY_FILE"
    fi
fi

# Companion en HTTPS prive sur le tailnet uniquement (jamais Funnel).
if tailscale serve --bg 8787 >/dev/null 2>&1; then
    echo "Companion publie en HTTPS prive sur le tailnet (tailscale serve, sans exposition publique)."
else
    echo "Note : tailscale serve non configure (activer MagicDNS + HTTPS dans la console Tailscale)."
fi

# Pare-feu local : n'ouvrir SSH et Companion que sur l'interface tailscale0.
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow in on tailscale0 to any port 22 proto tcp >/dev/null || true
    ufw allow in on tailscale0 to any port 8787 proto tcp >/dev/null || true
    echo "Regles ufw ajoutees pour tailscale0 uniquement (SSH + Companion)."
fi

IP_TS="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
DNS_TS="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d.get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null || true)"
echo "Tailscale IP : ${IP_TS:-inconnue}"
echo "Nom MagicDNS : ${DNS_TS:-$HOSTNAME_TS}"
echo "SSH prive   : ssh -i ~/.ssh/miles-box miles@${IP_TS:-<tailscale-ip>}"
echo "Companion   : http://${IP_TS:-<tailscale-ip>}:8787"
if [[ -n "$DNS_TS" ]]; then
    echo "Companion HTTPS (si tailscale serve actif) : https://${DNS_TS}"
fi
