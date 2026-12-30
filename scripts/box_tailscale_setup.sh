#!/bin/bash
# Installe et connecte Tailscale sur la box MILES (acces prive de confiance,
# aucune exposition publique : pas de Funnel, pas de redirection de port).
#
# Usage :
#   sudo bash scripts/box_tailscale_setup.sh [--hostname miles-box] [--key-file /chemin/cle]
#
# Sans --key-file, Tailscale affiche un lien d'autorisation a ouvrir dans le
# navigateur du proprietaire du compte (aucune cle a transmettre).
# Avec --key-file, la cle (tskey-...) est lue depuis un fichier racine-only,
# copiee dans un fichier temporaire 0600 puis supprimee : elle n'apparait
# jamais dans les arguments des processus.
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

# Etat Tailscale persistant dans MILES_DATA : survit aux redemarrages, aux
# bascules A/B et aux mises a jour (sinon /var/lib/tailscale reste dans le
# rootfs du slot et une nouvelle version redemande une autorisation a la main).
# On NE met PAS /var/lib/tailscale en lien symbolique : l'unite Debian utilise
# StateDirectory=tailscale et tailscaled refuse de demarrer si ce dossier est
# un lien (status=238/STATE_DIRECTORY). On surcharge plutot --state par un
# drop-in systemd vers MILES_DATA.
TS_PERSIST="/var/lib/miles-data/system/tailscale"
TS_DROPIN_DIR="/etc/systemd/system/tailscaled.service.d"
TS_DROPIN="$TS_DROPIN_DIR/10-miles-persist.conf"
if [[ -d /var/lib/miles-data ]]; then
    install -d -o root -g root -m 0700 "$TS_PERSIST"
    # Migration d'un etat rootfs existant (si l'etat persistant n'existe pas encore).
    if [[ -d /var/lib/tailscale && ! -L /var/lib/tailscale && -f /var/lib/tailscale/tailscaled.state && ! -f "$TS_PERSIST/tailscaled.state" ]]; then
        cp -a /var/lib/tailscale/. "$TS_PERSIST/" 2>/dev/null || true
    fi
    # Repare un ancien lien symbolique incompatible avec StateDirectory.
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
    systemctl daemon-reload
    echo "Etat Tailscale persistant : $TS_PERSIST/tailscaled.state (drop-in systemd)"
fi
systemctl enable tailscaled
systemctl restart tailscaled
sleep 2
if ! systemctl is-active --quiet tailscaled; then
    echo "ERREUR : tailscaled n'a pas demarre apres la configuration persistante." >&2
    systemctl status tailscaled --no-pager -l | head -12 >&2 || true
    exit 1
fi

# L'unite pose deja --operator=miles : `tailscale up` exige de rappeler ce
# reglage non par defaut sous peine d'erreur "mentioning all non-default flags".
OPERATOR_USER="${SUDO_USER:-miles}"
if [[ "$OPERATOR_USER" == "root" || -z "$OPERATOR_USER" ]]; then
    OPERATOR_USER="miles"
fi

TMP_KEY=""
cleanup() {
    if [[ -n "$TMP_KEY" && -f "$TMP_KEY" ]]; then
        shred -u "$TMP_KEY" 2>/dev/null || rm -f "$TMP_KEY"
    fi
}
trap cleanup EXIT

if [[ -n "$KEY_FILE" ]]; then
    [[ -r "$KEY_FILE" ]] || { echo "Cle illisible : $KEY_FILE" >&2; exit 1; }
    KEY="$(tr -d '[:space:]' < "$KEY_FILE")"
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
    tailscale up --auth-key="file:$TMP_KEY" --hostname="$HOSTNAME_TS" --operator="$OPERATOR_USER"
    cleanup
    TMP_KEY=""
    shred -u "$KEY_FILE" 2>/dev/null || rm -f "$KEY_FILE"
else
    echo "Connexion Tailscale : si un lien https://login.tailscale.com/a/... s'affiche,"
    echo "ouvrez-le dans le navigateur du compte Tailscale proprietaire pour autoriser la box."
    tailscale up --hostname="$HOSTNAME_TS" --operator="$OPERATOR_USER"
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
