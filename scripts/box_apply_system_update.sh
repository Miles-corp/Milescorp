#!/bin/bash
# Applique les correctifs systeme sur la box MILES (a executer en root).
# - installe le controleur A/B (rollback), grub-refresh et tunnel-helper
# - sauvegarde puis regenere grub.cfg (selection dynamique par grubenv)
# - active tailscale serve 8787 (HTTPS prive sur le tailnet, sans Funnel)
# - redemarre miles-ab-controller et miles-companion, puis verifie
# Aucun redemarrage de la box n'est effectue.
set -euo pipefail

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    echo "A executer en root : sudo bash $0" >&2
    exit 1
fi

SRC="/opt/Milescorp/hardware/packages/usb-installer"
GRUB_DIR="/boot/efi/EFI/MILES/grub"
GRUBENV="$GRUB_DIR/grubenv"
GRUB_ED="$(command -v grub-editenv || true)"
[[ -n "$GRUB_ED" ]] || GRUB_ED="/usr/bin/grub-editenv"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="/var/lib/miles-data/system/backups/box-update-$STAMP"

for f in miles-ab-controller miles-ab-grub-refresh miles-ab-grub.cfg; do
    [[ -f "$SRC/$f" ]] || { echo "Fichier source manquant : $SRC/$f" >&2; exit 1; }
done
[[ -f "$GRUBENV" ]] || { echo "grubenv introuvable : $GRUBENV" >&2; exit 1; }

install -d -o root -g root -m 0700 "$BACKUP_DIR"
cp -a "$GRUB_DIR/grub.cfg" "$BACKUP_DIR/grub.cfg" 2>/dev/null || true
cp -a "$GRUBENV" "$BACKUP_DIR/grubenv" 2>/dev/null || true
cp -a /usr/local/libexec/miles-ab-controller "$BACKUP_DIR/miles-ab-controller" 2>/dev/null || true
echo "Sauvegarde : $BACKUP_DIR"

install -o root -g root -m 0755 "$SRC/miles-ab-controller" /usr/local/libexec/miles-ab-controller
install -o root -g root -m 0755 "$SRC/miles-ab-grub-refresh" /usr/local/libexec/miles-ab-grub-refresh
if [[ -f "$SRC/miles-tunnel-helper" ]]; then
    install -o root -g root -m 0755 "$SRC/miles-tunnel-helper" /usr/local/libexec/miles-tunnel-helper
fi

# Etat GRUB sur : slot actif en premier, les deux slots sains, aucun essai en cours.
SLOT="$(grep -o 'rauc.slot=[AB]' /proc/cmdline | tail -n1 | cut -d= -f2 || true)"
if [[ "$SLOT" == "B" ]]; then ORDER="B A"; else ORDER="A B"; fi
"$GRUB_ED" "$GRUBENV" set ORDER="$ORDER" A_OK=1 A_TRY=0 B_OK=1 B_TRY=0
echo "grubenv : ORDER=$ORDER (slot actif ${SLOT:-inconnu})"

/usr/local/libexec/miles-ab-grub-refresh "$SRC/miles-ab-grub.cfg"
if command -v grub-script-check >/dev/null 2>&1; then
    grub-script-check "$GRUB_DIR/grub.cfg"
    echo "grub-script-check : OK"
fi

if command -v tailscale >/dev/null 2>&1; then
    if tailscale serve --bg 8787 >/dev/null 2>&1; then
        echo "tailscale serve 8787 : actif (HTTPS prive tailnet)"
    else
        echo "ATTENTION : tailscale serve non configure (activer MagicDNS/HTTPS dans la console Tailscale)" >&2
    fi
else
    echo "ATTENTION : tailscale absent" >&2
fi

systemctl daemon-reload
systemctl restart miles-ab-controller.service
systemctl restart miles-companion.service
sleep 3

for unit in miles-ab-controller.service miles-companion.service miles.service; do
    if systemctl is-active --quiet "$unit"; then
        echo "$unit : actif"
    else
        echo "ATTENTION : $unit inactif" >&2
        systemctl --no-pager -l status "$unit" | head -n 15 >&2 || true
        exit 1
    fi
done

if curl -fsS --max-time 8 http://127.0.0.1:8787/healthz >/dev/null 2>&1; then
    echo "Companion /healthz : OK"
else
    echo "ATTENTION : Companion /healthz indisponible" >&2
    exit 1
fi
if [[ -S /run/miles-ab/control.sock ]]; then
    echo "Socket controleur A/B : present"
else
    echo "ATTENTION : socket controleur A/B absent" >&2
    exit 1
fi
if command -v tailscale >/dev/null 2>&1; then
    echo "--- tailscale serve status"
    tailscale serve status 2>&1 | head -n 6 || true
    echo "--- tailscale ip"
    tailscale ip -4 2>/dev/null | head -n 1 || true
fi
echo "Termine sans redemarrage de la box."
