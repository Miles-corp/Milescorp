#!/usr/bin/env bash
# MILES — fabrication LOCALE de l'ISO d'installation.
#
# À lancer sous WSL, depuis ce dossier :
#   bash build-local.sh
#
# Il prépare ce que build-iso.sh ne doit jamais contenir en clair :
#   - une paire de clés SSH dédiée à la box (releases/, ignoré par Git) ;
#   - deux mots de passe aléatoires (utilisateur miles + secours root) ;
# puis il appelle build-iso.sh avec les hashes SHA-512 en environnement.
#
# Rien de tout cela n'est commité : releases/ est ignoré par Git.
set -euo pipefail

ISA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$ISA_DIR/../../.." && pwd)"
REL="$REPO_ROOT/releases"
mkdir -p "$REL"

KEY="$REL/miles-box_ed25519"
PUB="$KEY.pub"
AUTH="$REL/miles-box-authorized_keys"
CRED="$REL/miles-box-credentials.txt"

# --- 1. Clé SSH (créée une seule fois, réutilisée ensuite) ---
if [ ! -f "$KEY" ]; then
    command -v ssh-keygen >/dev/null 2>&1 || { echo "ERREUR : ssh-keygen absent."; exit 1; }
    ssh-keygen -t ed25519 -N '' -C "miles-box" -f "$KEY" >/dev/null
    echo "Clé SSH créée : $KEY"
else
    echo "Clé SSH existante : $KEY"
fi
cp -f "$PUB" "$AUTH"
chmod 600 "$KEY"
chmod 644 "$AUTH"

# --- 2. Mots de passe (créés une seule fois) ---
if [ ! -f "$CRED" ]; then
    UPW="$(openssl rand -base64 32 | tr -dc 'A-Za-z0-9' | cut -c1-20)"
    RPW="$(openssl rand -base64 32 | tr -dc 'A-Za-z0-9' | cut -c1-20)"
    umask 077
    {
        echo "# MILES box — identifiants locaux (NE JAMAIS COMMITER)"
        echo "# Lenovo ThinkCentre M75q Tiny — Debian 13"
        echo "user=miles"
        echo "password=$UPW"
        echo "root=$RPW"
        echo "ssh_key=$KEY"
    } > "$CRED"
    chmod 600 "$CRED"
    echo "Identifiants créés : $CRED"
else
    echo "Identifiants existants : $CRED"
fi

# 2 bis. Compte administrateur du site : mot de passe genere une fois,
# seul le hash part dans l'ISO ; le mot de passe reste dans releases/.
if ! grep -q '^site_password=' "$CRED" 2>/dev/null; then
    SITE_PW="$(openssl rand -base64 32 | tr -dc 'A-Za-z0-9' | cut -c1-20)"
    {
        echo "site_admin=admin"
        echo "site_password=$SITE_PW"
        echo "site_url=http://<ip-de-la-box>:8787"
    } >> "$CRED"
    echo "Mot de passe du site ajoute : $CRED"
fi
SITE_PW="$(sed -n 's/^site_password=//p' "$CRED" | head -1)"
[ -n "$SITE_PW" ] || { echo "ERREUR : site_password illisible dans $CRED."; exit 1; }
ADMIN_HASH_FILE="$REL/.site-admin-hash"
( cd "$REPO_ROOT" && python3 -c 'import sys; from app.interface.companion.auth import hash_password; print(hash_password(sys.argv[1]))' "$SITE_PW" ) > "$ADMIN_HASH_FILE"
chmod 600 "$ADMIN_HASH_FILE"
grep -q '^scrypt\$' "$ADMIN_HASH_FILE" || { echo "ERREUR : hash admin invalide."; exit 1; }
export MILES_ADMIN_HASH_FILE="$ADMIN_HASH_FILE"

# --- 3. Hashes (jamais affichés) ---
UPW="$(sed -n 's/^password=//p' "$CRED" | head -1)"
RPW="$(sed -n 's/^root=//p' "$CRED" | head -1)"
[ -n "$UPW" ] && [ -n "$RPW" ] || { echo "ERREUR : identifiants illisibles dans $CRED."; exit 1; }
USER_HASH="$(printf '%s' "$UPW" | openssl passwd -6 -salt miles1 -stdin)"
ROOT_HASH="$(printf '%s' "$RPW" | openssl passwd -6 -salt miles2 -stdin)"
unset UPW RPW
case "$USER_HASH$ROOT_HASH" in
    *'$6$'*) : ;;
    *) echo "ERREUR : hashage SHA-512 impossible."; exit 1 ;;
esac

export MILES_USER_HASH="$USER_HASH"
export MILES_ROOT_HASH="$ROOT_HASH"
export AUTHORIZED_KEYS_FILE="$AUTH"

# --- 4. Dossier de travail NATIF (ext4) ---
# Le repack des initrd sur /mnt/c (drvfs) prend ~40 min ; sur ext4, quelques
# minutes. L'ISO finale est de toute façon copiée dans releases/.
NATIVE_WORK="${MILES_ISO_WORK:-/root/miles-iso-work}"
mkdir -p "$NATIVE_WORK"
for FICHIER in SHA256SUMS; do
    if [ -f "$ISA_DIR/.usb-iso-build/$FICHIER" ] && [ ! -f "$NATIVE_WORK/$FICHIER" ]; then
        cp -f "$ISA_DIR/.usb-iso-build/$FICHIER" "$NATIVE_WORK/$FICHIER"
    fi
done
for NETINST in "$ISA_DIR"/.usb-iso-build/debian-*-amd64-netinst.iso; do
    [ -f "$NETINST" ] || continue
    if [ ! -f "$NATIVE_WORK/$(basename "$NETINST")" ]; then
        echo "Copie de l'ISO netinst vers $NATIVE_WORK (une seule fois)..."
        cp -f "$NETINST" "$NATIVE_WORK/"
    fi
done
export WORK="$NATIVE_WORK"
export OUTDIR="$NATIVE_WORK/out"

cd "$ISA_DIR"
exec bash "$ISA_DIR/build-iso.sh"
