#!/usr/bin/env bash
# Reconstruit l'ISO MILES et la copie dans Downloads. Usage :
#   wsl -d Ubuntu -- bash ./rebuild-iso.sh [chemin_du_depot]
set -euo pipefail

REPO="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
DOWN="/mnt/c/Users/StanC/Downloads"
ISO_COPY="miles-test-vm.iso"

log() { printf '== %s\n' "$*"; }
die() { printf 'ERREUR: %s\n' "$*" >&2; exit 1; }

[ -d "$REPO" ] || die "depot introuvable: $REPO"
log "depot : $REPO"

free_kb=$(df -Pk /mnt/c | awk 'NR==2{print $4}')
log "espace libre C: $((free_kb / 1024)) Mo"
[ "$free_kb" -ge 3145728 ] || die "moins de 3 Go libres, construction refusee"

cands=()
for f in \
  "$REPO/.build-vm/build-iso.sh" \
  "$REPO/.build-vm/make-iso.sh" \
  "$REPO/hardware/packages/usb-installer/build.sh" \
  "$REPO/hardware/packages/usb-installer/build-iso.sh" \
  "$REPO/scripts/build-iso.sh" \
  "$REPO/build-iso.sh"
do
  [ -f "$f" ] && cands+=("$f")
done

if [ ${#cands[@]} -eq 0 ]; then
  log "aucun script canonique, recherche dans le depot"
  mapfile -t cands < <(
    find "$REPO" -type f \( -name '*iso*.sh' -o -name 'build*.sh' \) \
      -not -path '*/node_modules/*' -not -path '*/.git/*' 2>/dev/null | head -20
  )
fi

if [ ${#cands[@]} -eq 0 ]; then
  log "aucun script trouve. Cibles make contenant 'iso' :"
  grep -nE '^[A-Za-z0-9_.-]*iso[A-Za-z0-9_.-]*:' "$REPO/Makefile" 2>/dev/null || echo "  (pas de Makefile)"
  die "rien a lancer automatiquement"
fi

if [ ${#cands[@]} -ne 1 ]; then
  log "plusieurs candidats, rien n'est lance :"
  printf '   %s\n' "${cands[@]}"
  printf 'Relance avec le bon script en 1er argument.\n'
  exit 2
fi

log "construction via ${cands[0]}"
start=$(date +%s)
bash "${cands[0]}"

iso=$(find "$REPO" -type f -name '*.iso' -newermt "@$start" -size +300M 2>/dev/null | head -1)
if [ -z "$iso" ]; then
  iso=$(find "$REPO" -type f -name '*.iso' -size +300M -printf '%T@ %p\n' 2>/dev/null \
        | sort -rn | head -1 | cut -d' ' -f2- || true)
fi
[ -n "$iso" ] || die "aucun .iso de plus de 300 Mo produit"

log "ISO produite : $iso"
printf '   taille : %s MiB\n' "$(( $(stat -c%s "$iso") / 1048576 ))"
sha256sum "$iso"

mkdir -p "$DOWN"
cp -f "$iso" "$DOWN/$ISO_COPY"
sync
log "copie prete : C:\\Users\\StanC\\Downloads\\$ISO_COPY"
sha256sum "$DOWN/$ISO_COPY"