#!/usr/bin/env bash
# MILES — restauration des données d'une box après migration A/B.
#
# Restaure uniquement les chemins produits par box_backup.sh :
#   opt/Milescorp/data, opt/Milescorp/.env, home/miles/.ssh, etc/miles-tunnel
#
# Contrat :
# - vérifie l'empreinte SHA-256 si le fichier .sha256 est fourni ;
# - refuse les archives contenant autre chose que les chemins autorisés ;
# - refuse d'écraser un fichier existant sans --force ;
# - remet les modes sensibles (0600 .env, 0700 .ssh) ;
# - ne démarre aucun service et n'affiche jamais de contenu.
#
# Usage :
#   sudo bash box_restore.sh --archive backup.tar.gz --root /
#   sudo bash box_restore.sh --archive backup.tar.gz --root / --force
#   bash box_restore.sh --archive test.tar.gz --root /tmp/fausse-box
set -euo pipefail

ARCHIVE=""
ROOT="/"
FORCE=0
ALLOWED=(
  "opt/Milescorp/data"
  "opt/Milescorp/.env"
  "home/miles/.ssh"
  "etc/miles-tunnel"
)

usage() { sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --archive) ARCHIVE="${2:-}"; shift 2 ;;
    --root) ROOT="${2:-}"; shift 2 ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage ;;
    *) echo "option inconnue: $1" >&2; exit 2 ;;
  esac
done

[ -n "$ARCHIVE" ] || { echo "ERREUR: --archive requis" >&2; exit 2; }
[ -f "$ARCHIVE" ] || { echo "ERREUR: archive absente" >&2; exit 1; }
umask 077

if [ -f "$ARCHIVE.sha256" ]; then
  ( cd "$(dirname "$ARCHIVE")" && sha256sum -c "$(basename "$ARCHIVE").sha256" >/dev/null ) \
    || { echo "ERREUR: empreinte invalide, archive refusée" >&2; exit 1; }
  echo "empreinte : OK"
else
  echo "ATTENTION: aucune empreinte .sha256 fournie" >&2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
if [ "$(id -u)" -eq 0 ]; then
  tar -xzf "$ARCHIVE" -C "$TMP" --numeric-owner
else
  tar -xzf "$ARCHIVE" -C "$TMP" --no-same-owner
fi

while IFS= read -r -d '' entry; do
  relative="${entry#"$TMP"/}"
  ok=0
  for allowed in "${ALLOWED[@]}"; do
    case "$relative" in
      "$allowed"|"$allowed"/*) ok=1; break ;;
    esac
    case "$allowed" in
      "$relative"/*) ok=1; break ;;
    esac
  done
  if [ "$ok" -ne 1 ]; then
    echo "ERREUR: chemin non autorisé dans l'archive: $relative" >&2
    exit 1
  fi
done < <(find "$TMP" -mindepth 1 -print0)

for relative in "${ALLOWED[@]}"; do
  source_path="$TMP/$relative"
  [ -e "$source_path" ] || continue
  target="$ROOT/$relative"
  if [ -e "$target" ] && [ "$FORCE" -ne 1 ]; then
    echo "ERREUR: $relative existe déjà (utiliser --force)" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$target")"
  cp -a "$source_path" "$target"
  echo "restauré : $relative"
done

[ ! -e "$ROOT/opt/Milescorp/.env" ] || chmod 600 "$ROOT/opt/Milescorp/.env"
[ ! -e "$ROOT/home/miles/.ssh" ] || chmod 700 "$ROOT/home/miles/.ssh"
[ ! -e "$ROOT/etc/miles-tunnel" ] || chmod 750 "$ROOT/etc/miles-tunnel"
echo "restauration terminée ; vérifier les propriétaires avant redémarrage des services."
