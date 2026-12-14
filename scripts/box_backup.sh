#!/usr/bin/env bash
# MILES — sauvegarde des données de box avant migration A/B.
#
# Sauvegarde uniquement les données propres à la box, jamais l'OS :
#   /opt/Milescorp/data      comptes, sessions, appairage, base Companion
#   /opt/Milescorp/.env      configuration MILES (secrets locaux)
#   /home/miles/.ssh         clés SSH autorisées
#   /etc/miles-tunnel        configuration du tunnel
#
# Contrat :
# - lecture seule sur la source ; aucune sortie réseau ;
# - archive 0600 + empreinte SHA-256 ;
# - chiffrement facultatif (age ou gpg) : le clair est supprimé après succès ;
# - n'affiche jamais le contenu d'un fichier ni un secret.
#
# Usage :
#   sudo bash box_backup.sh --out /chemin/hors-box
#   sudo bash box_backup.sh --out /chemin --age destinataire.age.pub
#   bash box_backup.sh --out /tmp/test --root /tmp/fausse-box   # test local
set -euo pipefail

OUT=""
ROOT="/"
AGE_RECIPIENT=""
GPG_RECIPIENT=""
PATHS=(
  "opt/Milescorp/data"
  "opt/Milescorp/.env"
  "home/miles/.ssh"
  "etc/miles-tunnel"
)

usage() {
  sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT="${2:-}"; shift 2 ;;
    --root) ROOT="${2:-}"; shift 2 ;;
    --age) AGE_RECIPIENT="${2:-}"; shift 2 ;;
    --gpg) GPG_RECIPIENT="${2:-}"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "option inconnue: $1" >&2; exit 2 ;;
  esac
done

[ -n "$OUT" ] || { echo "ERREUR: --out requis" >&2; exit 2; }
case "$AGE_RECIPIENT$GPG_RECIPIENT" in
  *" "*|*$'\n'*) echo "ERREUR: destinataire invalide" >&2; exit 2 ;;
esac
[ -z "$AGE_RECIPIENT" ] || [ -z "$GPG_RECIPIENT" ] \
  || { echo "ERREUR: choisir age ou gpg, pas les deux" >&2; exit 2; }

umask 077
mkdir -p "$OUT"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
NAME="miles-box-backup-$STAMP.tar.gz"
ARCHIVE="$OUT/$NAME"
LIST="$(mktemp)"
trap 'rm -f "$LIST"' EXIT

FOUND=0
for relative in "${PATHS[@]}"; do
  source_path="$ROOT/$relative"
  if [ -e "$source_path" ]; then
    printf '%s\n' "$relative" >> "$LIST"
    FOUND=$((FOUND + 1))
  else
    echo "ABSENT: $relative (ignoré)" >&2
  fi
done
[ "$FOUND" -gt 0 ] || { echo "ERREUR: aucune donnée à sauvegarder" >&2; exit 1; }

tar --numeric-owner -C "$ROOT" -czf "$ARCHIVE" -T "$LIST"
chmod 600 "$ARCHIVE"
( cd "$OUT" && sha256sum "$NAME" > "$NAME.sha256" && chmod 600 "$NAME.sha256" )
echo "archive : $ARCHIVE ($(stat -c%s "$ARCHIVE") octets)"

FINAL="$ARCHIVE"
if [ -n "$AGE_RECIPIENT" ]; then
  command -v age >/dev/null 2>&1 || { echo "ERREUR: age absent" >&2; exit 1; }
  age -r "$AGE_RECIPIENT" -o "$ARCHIVE.age" "$ARCHIVE"
  chmod 600 "$ARCHIVE.age"
  ( cd "$OUT" && sha256sum "$NAME.age" > "$NAME.age.sha256" && chmod 600 "$NAME.age.sha256" )
  rm -f "$ARCHIVE"
  FINAL="$ARCHIVE.age"
  echo "chiffrée (age) : $FINAL"
elif [ -n "$GPG_RECIPIENT" ]; then
  command -v gpg >/dev/null 2>&1 || { echo "ERREUR: gpg absent" >&2; exit 1; }
  gpg --batch --yes --trust-model always -e -r "$GPG_RECIPIENT" -o "$ARCHIVE.gpg" "$ARCHIVE"
  chmod 600 "$ARCHIVE.gpg"
  ( cd "$OUT" && sha256sum "$NAME.gpg" > "$NAME.gpg.sha256" && chmod 600 "$NAME.gpg.sha256" )
  rm -f "$ARCHIVE"
  FINAL="$ARCHIVE.gpg"
  echo "chiffrée (gpg) : $FINAL"
fi

echo "Empreinte : $(cat "$FINAL.sha256" | cut -d' ' -f1)"
echo "Transférer hors de la box, puis tester une restauration avant tout effacement."
