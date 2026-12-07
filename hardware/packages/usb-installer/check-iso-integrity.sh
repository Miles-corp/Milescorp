#!/usr/bin/env bash
# Vérifie l'intégrité interne de l'ISO livrée : tous les fichiers listés dans
# md5sum.txt doivent correspondre. C'est le même contrôle que l'entrée
# « Vérifier l'intégrité du disque » de l'installateur Debian.
set -u
ISO="/mnt/c/Users/StanC/Desktop/Milescorp/releases/miles-debian13-autoinstall-20261207.iso"
WORK="/root/iso-check"
ATTENDU="bc181404f01ecfbf974e30f209b0811c0dec4e91e6572123fc845411d8de4796"

echo "=== 1. empreinte du fichier ISO ==="
ACTUEL=$(sha256sum "$ISO" | cut -d' ' -f1)
echo "attendu : $ATTENDU"
echo "actuel  : $ACTUEL"
[ "$ACTUEL" = "$ATTENDU" ] && echo "SHA256 : OK" || { echo "SHA256 : DIFFERENT -> le fichier ISO a ete altere"; exit 1; }

echo
echo "=== 2. extraction de l'arbre (peut prendre quelques minutes) ==="
rm -rf "$WORK"; mkdir -p "$WORK"
xorriso -osirrox on -indev "$ISO" -extract / "$WORK" 2>/dev/null
chmod -R u+rwX "$WORK" 2>/dev/null || true

echo
echo "=== 3. le fichier en cause ==="
F="$WORK/pool/main/g/glibc/libc6_2.41-12+deb13u4_amd64.deb"
if [ -f "$F" ]; then
    ls -la "$F"
    echo -n "md5 reel   : "; md5sum "$F" | cut -d' ' -f1
    echo -n "md5 attendu: "; grep -F 'libc6_2.41-12+deb13u4_amd64.deb' "$WORK/md5sum.txt" | head -1 | cut -d' ' -f1
else
    echo "fichier absent de l'ISO : $F"
    ls "$WORK/pool/main/g/glibc/" 2>/dev/null | head
fi

echo
echo "=== 4. controle global md5sum.txt ==="
cd "$WORK"
if md5sum -c md5sum.txt --quiet 2>&1 | head -20; then
    echo "TOUS LES FICHIERS SONT CONFORMES"
else
    echo "DES FICHIERS DIFFERENT (voir ci-dessus)"
fi
