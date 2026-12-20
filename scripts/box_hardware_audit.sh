#!/bin/bash
# Audit matériel et système de la box MILES (lecture seule).
# Usage : bash scripts/box_hardware_audit.sh [fichier_sortie]
# Certaines informations (barrettes RAM, SMART) nécessitent root : sudo bash ...
set -uo pipefail

DEFAULT_OUT="/var/lib/miles-data/system/hardware-audit.txt"
if [[ -n "${1:-}" ]]; then
    OUT="$1"
elif [[ -w "$(dirname "$DEFAULT_OUT")" ]]; then
    OUT="$DEFAULT_OUT"
else
    OUT="/tmp/hardware-audit.txt"
fi

{
    echo "== Date"
    date -Is
    echo "== Version système"
    cat /etc/miles-system-version 2>/dev/null || true
    echo "== DMI"
    for f in sys_vendor product_name product_version board_name bios_version; do
        [[ -r "/sys/class/dmi/id/$f" ]] && echo "$f: $(cat "/sys/class/dmi/id/$f")"
    done
    echo "== CPU"
    lscpu 2>/dev/null || true
    echo "== RAM"
    free -h 2>/dev/null || true
    if [[ "${EUID:-$(id -u)}" -eq 0 ]] && command -v dmidecode >/dev/null 2>&1; then
        echo "-- Barrettes mémoire (dmidecode)"
        dmidecode -t memory 2>/dev/null | grep -E "Size:|Locator:|Type:|Speed:|Manufacturer:|Part Number:" | head -n 40
    fi
    echo "== STOCKAGE"
    lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,MODEL 2>/dev/null || true
    df -h / /var/lib/miles-data 2>/dev/null || true
    if command -v smartctl >/dev/null 2>&1; then
        if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
            echo "-- SMART NVMe"
            smartctl -H -A /dev/nvme0 2>&1 | head -n 30
        else
            echo "smartctl présent (relancer avec sudo pour le rapport SMART)"
        fi
    else
        echo "smartctl absent (paquet smartmontools non installé)"
    fi
    echo "== AUDIO"
    aplay -l 2>&1 || true
    arecord -l 2>&1 || true
    cat /proc/asound/cards 2>/dev/null || true
    echo "== VIDÉO / USB"
    ls -l /dev/video* 2>&1 || true
    for d in /sys/bus/usb/devices/*/product; do
        [[ -r "$d" ]] && cat "$d"
    done 2>/dev/null || true
    echo "== TEMPÉRATURES"
    for z in /sys/class/thermal/thermal_zone*; do
        if [[ -r "$z/temp" ]]; then
            echo "$(cat "$z/type" 2>/dev/null): $(cat "$z/temp")"
        fi
    done
    command -v sensors >/dev/null 2>&1 && sensors 2>/dev/null | head -n 30 || true
    echo "== SERVICES"
    for unit in miles miles-companion miles-ab-controller miles-ab-health rauc ollama tailscaled miles-ab-auto.timer; do
        printf '%s: ' "$unit"
        systemctl is-active "$unit" 2>/dev/null || true
    done
    echo "== RAUC"
    rauc status 2>&1 | head -n 20 || true
    echo "== UPTIME / CHARGE"
    uptime 2>/dev/null || true
} | tee "$OUT"
chmod 0644 "$OUT" 2>/dev/null || true
echo "Rapport enregistré : $OUT"
