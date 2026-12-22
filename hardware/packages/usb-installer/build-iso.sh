#!/usr/bin/env bash
# MILES — fabrique l'ISO d'installation AUTOMATIQUE Debian 13 + provision MILES.
#
# À lancer SOUS WSL (Ubuntu) depuis le dépôt :
#   bash hardware/packages/usb-installer/build-iso.sh
#
# Ce que fait ce script :
#   1. télécharge l'ISO netinst Debian 13 officielle (si absente) ;
#   2. VÉRIFIE son SHA256 contre le fichier officiel SHA256SUMS ;
#   3. te demande root/user mot de passe (hash SHA-512 sur place, JAMAIS
#      écrit en clair ni commité) ;
#   4. construit la payload source MILES (sans .git, .env, données, vidéos) ;
#   5. injecte preseed.cfg dans l'initrd + /files (payload, provision) ;
#   6. coupe les délais des menus de démarrage (BIOS + UEFI) ;
#   7. regénère l'ISO hybride dans releases/ + SHA256SUMS.
#
# Sécurité : aucun secret dans l'ISO (clé API MILES = saisie après, --setup).
set -euo pipefail

# ---------------------------------------------------------------- CONFIG
DEBIAN_DIR="${DEBIAN_DIR:-https://cdimage.debian.org/debian-cd/current/amd64/iso-cd}"
NETINST_PATTERN='debian-[0-9.]+-amd64-netinst\.iso'
WORK="${WORK:-$PWD/.usb-iso-build}"
OUTDIR="${OUTDIR:-$WORK/out}"
ISA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$ISA_DIR/../../.." && pwd)"

command -v xorriso  >/dev/null 2>&1 || { echo "ERREUR : xorriso absent. sudo apt install xorriso"; exit 1; }
command -v cpio     >/dev/null 2>&1 || { echo "ERREUR : cpio absent. sudo apt install cpio"; exit 1; }
command -v curl     >/dev/null 2>&1 || { echo "ERREUR : curl absent."; exit 1; }
command -v sha256sum >/dev/null 2>&1 || { echo "ERREUR : sha256sum absent."; exit 1; }
command -v openssl  >/dev/null 2>&1 || { echo "ERREUR : openssl absent (hash des mots de passe)."; exit 1; }
command -v tar      >/dev/null 2>&1 || { echo "ERREUR : tar absent."; exit 1; }

mkdir -p "$WORK" "$OUTDIR"

# ------------------------------------------------- 1-2. ISO + VÉRIFICATION
echo "=== 1/6 — Recuperation de l'ISO Debian 13 officielle ==="
( cd "$WORK"
  if [ ! -f SHA256SUMS ]; then
    echo "Telechargement de SHA256SUMS ..."
    curl -fsSL -o SHA256SUMS.tmp "$DEBIAN_DIR/SHA256SUMS"
    mv SHA256SUMS.tmp SHA256SUMS
  fi
  ISO_NAME=$(grep -oE "$NETINST_PATTERN" SHA256SUMS | head -n1)
  [ -n "$ISO_NAME" ] || { echo "ERREUR : nom d'ISO introuvable dans SHA256SUMS (miroir change ?)"; exit 1; }
  echo "ISO cible : $ISO_NAME"
  if [ ! -f "$ISO_NAME" ]; then
    echo "Telechargement (~756 Mo, depends de ta connexion) ..."
    curl -fL --progress-bar -o "$ISO_NAME.part" "$DEBIAN_DIR/$ISO_NAME"
    mv "$ISO_NAME.part" "$ISO_NAME"
  else
    echo "Deja presente : $ISO_NAME"
  fi
  echo "Verification du SHA256 (obligatoire) ..."
  if grep " $ISO_NAME\$" SHA256SUMS | sha256sum -c -; then
    echo "SHA256 : OK"
  else
    echo "ERREUR : SHA256 NON CONFORME — ISO refusee, suppression."
    rm -f "$ISO_NAME"; exit 1
  fi
)
ISO="$(ls -1 "$WORK"/debian-*-amd64-netinst.iso | head -n1)"

# ------------------------------------------------- 3. MOTS DE PASSES (interactif)
echo
echo "=== 2/6 — Mots de passe de l'installation ==="
echo "Ils sont hashes en SHA-512 puis ECRITS UNIQUEMENT dans le preseed genere"
echo "(dossier temporaire de build, jamais dans Git). Root n'aura PAS de login."
if [ -n "${MILES_USER_HASH:-}" ] && [ -n "${MILES_ROOT_HASH:-}" ]; then
    # Mode non-interactif : les hashes sont fournis par l'environnement
    # (jamais de mot de passe en clair dans la commande / les journaux).
    USER_HASH="$MILES_USER_HASH"
    ROOT_HASH="$MILES_ROOT_HASH"
    echo "Hashes fournis via MILES_USER_HASH / MILES_ROOT_HASH (mode automatique)."
else
    while true; do
        read -r -s -p "Mot de passe du compte 'miles' : " UPW; echo
        read -r -s -p "Confirmation                       : " UPW2; echo
        [ "$UPW" = "$UPW2" ] && [ -n "$UPW" ] && break
        echo "Les mots de passe ne correspondent pas (ou sont vides). Recommence."
    done
    if [ "${MILES_SAME_PASSWORD:-0}" = "1" ]; then
        RPW="$UPW"
    else
        read -r -s -p "Mot de passe de secours root (admin hors connexion, jamais expose) : " RPW; echo
    fi
    # -stdin : sans ce drapeau, OpenSSL 3.x attend le terminal et se bloque
    # quand l'entree est un tube (reproduit sous WSL Ubuntu, OpenSSL 3.5.5).
    USER_HASH="$(printf '%s' "$UPW" | openssl passwd -6 -salt miles1 -stdin 2>/dev/null)"
    ROOT_HASH="$(printf '%s' "$RPW" | openssl passwd -6 -salt miles2 -stdin 2>/dev/null)"
    unset UPW UPW2 RPW
    [ -n "$USER_HASH" ] && [ -n "$ROOT_HASH" ] || { echo "ERREUR : hashage impossible (openssl)."; exit 1; }
fi
case "$USER_HASH$ROOT_HASH" in
    *'$6$'*) : ;;
    *) echo "ERREUR : les hashes fournis ne sont pas des SHA-512 crypt (\$6\$)."; exit 1 ;;
esac
echo "Hashes SHA-512 presents."

# ------------------------------------------------- 4. PAYLOAD SOURCE MILES
echo "=== 3/6 — Construction de la payload MILES ==="
PAYLOAD="$WORK/miles-source.tar.gz"
LISTE="$WORK/payload-files.txt"
# Une LISTE de fichiers (et non un tar lancé sur le dépôt) : le dossier de
# build contient l'ISO de 792 Mo et vit DANS le dépôt — un exclude mal
# apparié l'aurait archivée dans la payload (run precedent : blocage).
( cd "$REPO_ROOT"
  find . \
    \( -path './.git' -o -path './.usb-iso-build' -o -path '*/.usb-iso-build' -o -path './data' \
       -o -path './logs' -o -path './releases' -o -path './experiments' \
       -o -path './docs/marketing'       -o -path './brag-output-*' -o -path './.manus' -o -path '*/.manus' \
       -o -path './CLIP' \
       -o -path '*/__pycache__' -o -path '*/.venv' -o -path '*/node_modules' \) \
    -prune -o -type f \
    ! -name '*.pyc' ! -name '*.mp4' ! -name '*.wav' ! -name '*.mkv' \
    -print | sed 's|^\./||' > "$LISTE"
)
# Filtres de secrets : .env reels, cles, JSON de config reel (les .example
# restent, ils sont voulus dans la payload).
grep -vE '(^|/)(\.env$|\.env\.(local|prod|production|dev|test|backup|bak|old)$|auth\.json$|[^/]+\.pem$|[^/]+\.key$|config/config\.json$)' \
    "$LISTE" > "$LISTE.f"
grep -E '(^|/)(\.env\.example|config\.json\.example)$' "$LISTE" >> "$LISTE.f" 2>/dev/null || true
# Seul certificat public RAUC (clé de vérification) : aucune clé privée n'est
# réintroduite dans la payload.
if [ -f "$REPO_ROOT/hardware/packages/updates/rauc-cert.pem" ]; then
    echo "hardware/packages/updates/rauc-cert.pem" >> "$LISTE.f"
fi
sort -u "$LISTE.f" > "$LISTE"
rm -f "$LISTE.f"

# Garde-fous avant archivage.
if grep -qE '(^|/)(\.env$|auth\.json$)' "$LISTE" \
   || grep -qE 'docs/marketing|brag-output|\.usb-iso-build|^\.git/|\.manus' "$LISTE"; then
    echo "ERREUR : la liste de la payload contient un element interdit :"
    grep -E '(^|/)(\.env$|auth\.json$)|docs/marketing|brag-output|\.usb-iso-build|\.manus' "$LISTE" | head -5
    exit 1
fi
# Le service demarre `python3 miles.py` depuis /opt/Milescorp : exiger le
# fichier au sommet de la payload (un --strip-components mal place
# l'avait fait disparaitre, service en boucle de redemarrage).
grep -qx 'miles.py' "$LISTE" || { echo "ERREUR : miles.py absent du sommet de la payload."; exit 1; }
NB_FILES=$(wc -l < "$LISTE")
echo "Fichiers retenus : $NB_FILES"
[ "$NB_FILES" -ge 100 ] || { echo "ERREUR : liste anormalement courte ($NB_FILES)."; exit 1; }

tar -czf "$PAYLOAD" -C "$REPO_ROOT" -T "$LISTE"
[ -s "$PAYLOAD" ] || { echo "ERREUR : payload vide ($PAYLOAD)."; exit 1; }
TAILLE_PAYLOAD=$(stat -c%s "$PAYLOAD")
if [ "$TAILLE_PAYLOAD" -gt 41943040 ]; then   # 40 Mo max : anomalie evidente
    echo "ERREUR : payload de $((TAILLE_PAYLOAD / 1024 / 1024)) Mo (attendu < 40 Mo)."
    exit 1
fi
echo "Payload : $((TAILLE_PAYLOAD / 1024)) Ko ($PAYLOAD)"

# ------------------------------------------------- 5. PRESEED INSTANCIÉ
echo "=== 4/6 — Generation du preseed ==="
PRESED="$WORK/preseed.cfg"
sed -e "s|@@MILES_USER_HASH@@|$USER_HASH|" \
    -e "s|@@MILES_ROOT_HASH@@|$ROOT_HASH|" \
    "$ISA_DIR/preseed.cfg" > "$PRESED"
if grep -qE '@@MILES_(USER|ROOT)_HASH@@' "$PRESED"; then
    echo "ERREUR : jeton de hash non remplace dans le preseed."
    exit 1
fi
echo "Preseed genere (hashes substitutes)."

mkdir -p "$WORK/files"
cp "$PAYLOAD"                       "$WORK/files/miles-source.tar.gz"
cp "$ISA_DIR/miles-provision.sh"     "$WORK/files/miles-provision.sh"
cp "$ISA_DIR/miles-provision.service" "$WORK/files/miles-provision.service"
cp "$ISA_DIR/miles-late.sh" "$WORK/files/miles-late.sh"
chmod +x "$WORK/files/miles-late.sh"

# Paquet MILES_API M048.2-A : archive separee de la payload principale (limite
# 40 Mo), empreinte et taille verifiees avant embarquement dans l'ISO.
API_PACKAGE="${MILES_API_PACKAGE:-$REPO_ROOT/releases/miles-api-0.2.0-M048.2-A-amd64.tar.gz}"
API_SHA256_EXPECTED="efb9c94e020aecf93e73b4c16cfb3e1533ea8f711ca1c1b1ba786480ac574280"
API_SIZE_EXPECTED=3915126
if [ ! -f "$API_PACKAGE" ]; then
    echo "ERREUR : paquet MILES_API M048.2-A absent ($API_PACKAGE)."
    exit 1
fi
if [ "$(stat -c%s "$API_PACKAGE")" != "$API_SIZE_EXPECTED" ] \
   || [ "$(sha256sum "$API_PACKAGE" | awk '{print $1}')" != "$API_SHA256_EXPECTED" ]; then
    echo "ERREUR : paquet MILES_API M048.2-A non conforme (taille ou SHA-256)."
    exit 1
fi
cp "$API_PACKAGE" "$WORK/files/miles-api-0.2.0-M048.2-A-amd64.tar.gz"
chmod 0644 "$WORK/files/miles-api-0.2.0-M048.2-A-amd64.tar.gz"
echo "Paquet MILES_API M048.2-A embarque (SHA-256 verifie)."

if [ -n "${MILES_BOX_IDENTITY_FILE:-}" ] && [ -f "$MILES_BOX_IDENTITY_FILE" ]; then
    cp "$MILES_BOX_IDENTITY_FILE" "$WORK/files/box-identity.json"
    chmod 600 "$WORK/files/box-identity.json"
    echo "Identite de la box embarquee (QR et code fournis avec l'ISO)."
fi
# Hash du premier administrateur du site (aucun mot de passe en clair).
if [ -n "${MILES_ADMIN_HASH_FILE:-}" ] && [ -f "$MILES_ADMIN_HASH_FILE" ]; then
    cp "$MILES_ADMIN_HASH_FILE" "$WORK/files/admin-hash"
    chmod 600 "$WORK/files/admin-hash"
    echo "Hash du premier administrateur embarque."
else
    echo "ATTENTION : hash admin absent — le site demandera une creation manuelle."
fi

# Clé SSH publique : accès « clé seulement » au système installé.
# Générée localement par build-local.sh dans releases/ (jamais commitée).
KEYS_FILE="${AUTHORIZED_KEYS_FILE:-$REPO_ROOT/releases/miles-box-authorized_keys}"
if [ -f "$KEYS_FILE" ]; then
    cp "$KEYS_FILE" "$WORK/files/authorized_keys"
    chmod 644 "$WORK/files/authorized_keys"
    grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-)' "$WORK/files/authorized_keys" \
        || { echo "ERREUR : $KEYS_FILE ne contient aucune clé SSH publique."; exit 1; }
    echo "Cle SSH publique embarquee ($(wc -l < "$WORK/files/authorized_keys") ligne(s))."
else
    echo "ERREUR : cle SSH publique absente ($KEYS_FILE)."
    echo "         Lance d'abord : bash $ISA_DIR/build-local.sh"
    exit 1
fi

# ngrok (tunnel public) : binaire officiel linux-amd64, embarque dans l'ISO.
# Sans lui, le site reste utilisable mais le tunnel ne peut pas demarrer.
NGROK_TGZ="${MILES_NGROK_TGZ:-$WORK/ngrok.tgz}"
if [ ! -f "$NGROK_TGZ" ]; then
    curl -fsSL -o "$NGROK_TGZ" \
        https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz \
        || echo "ATTENTION : telechargement de ngrok impossible (tunnel absent de l'ISO)."
fi
if [ -f "$NGROK_TGZ" ] && tar -xzf "$NGROK_TGZ" -C "$WORK/files" ngrok 2>/dev/null; then
    chmod 0755 "$WORK/files/ngrok"
    sha256sum "$WORK/files/ngrok" > "$WORK/files/ngrok.sha256"
    echo "ngrok embarque ($(du -h "$WORK/files/ngrok" | cut -f1))."
else
    echo "ATTENTION : ngrok non embarque - le tunnel devra etre installe sur la box."
fi

# Cloudflare Tunnel (fournisseur recommande) : binaire officiel linux-amd64.
CF_BIN="$WORK/cloudflared"
if [ ! -f "$CF_BIN" ]; then
    curl -fsSL -o "$CF_BIN" \
        https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 \
        || echo "ATTENTION : telechargement de cloudflared impossible."
fi
if [ -f "$CF_BIN" ]; then
    chmod 0755 "$CF_BIN"
    sha256sum "$CF_BIN" > "$WORK/files/cloudflared.sha256"
    cp "$CF_BIN" "$WORK/files/cloudflared"
    echo "cloudflared embarque ($(du -h "$CF_BIN" | cut -f1))."
else
    echo "ATTENTION : cloudflared non embarque."
fi

# ------------------------------------------------- 6. INITRD + MENUS
# Nettoyage des extraits d une execution precedente (evite les residus console=ttyS0)
rm -f "$WORK"/initrd.gz "$WORK"/initrd-new.gz "$WORK"/grub.cfg "$WORK"/isolinux.cfg
# xorriso restitue les modes de l'ISO (dossiers en 0555) : sans ce chmod, un
# build sans root ne peut ni vider ni reecrire les extraits precedents.
chmod -R u+rwX "$WORK"/initrd-* 2>/dev/null || true
rm -rf "$WORK"/initrd "$WORK"/initrd-* "$WORK"/isolinux "$WORK"/verify
echo "=== 5/6 — Injection dans les DEUX initrd et coupes des delais ==="
# DEUX initrd coexistent : l'initrd TEXTE (/install.amd/initrd.gz) et
# l'initrd GRAPHIQUE (/install.amd/gtk/initrd.gz) — l'entree par defaut
# de GRUB (« Graphical install », écran debian 13) charge LE GTK.
# Sans injection dans les deux, le boot graphique demarre SANS preseed
# (reproduit le 29/10 en QEMU UEFI : « Failed to retrieve the
# preconfiguration file ... non-automated mode »).
MAP_INITRD=()
for CHEMIN_INITRD in /install.amd/initrd.gz /install.amd/gtk/initrd.gz; do
    NOM=$(basename "$CHEMIN_INITRD")
    DOSSIER="$WORK/initrd-$(echo "$CHEMIN_INITRD" | tr '/' '_')"
    xorriso -osirrox on -indev "$ISO" -extract "$CHEMIN_INITRD" "$DOSSIER/initrd.gz" 2>/dev/null \
        || { echo "ERREUR : extraction de $CHEMIN_INITRD impossible."; exit 1; }
    # Les extraits xorriso sont en lecture seule (modes de l'ISO) : on les
    # rend modifiables pour le repack, y compris sans root.
    chmod -R u+rwX "$DOSSIER" 2>/dev/null || true

    # Zero residu : cpio sans -u refuse d'ecraser un fichier plus recent,
    # un dossier non vide melange l'ancien et le nouveau contenu.
    rm -rf "$DOSSIER/arbre"
    mkdir -p "$DOSSIER/arbre"
    ( cd "$DOSSIER/arbre"
      gzip -dc ../initrd.gz > initrd.cpio 2>/dev/null \
          || { echo "ERREUR : $CHEMIN_INITRD non gzip (zstd ?)"; exit 1; }
      cpio -idm --quiet < initrd.cpio
      rm -f initrd.cpio
      cp "$PRESED" ./preseed.cfg
      # Le S30 de Debian 13 echoue dans cette image ("Illegal number") et
      # n'applique pas le preseed de facon fiable. On le neutralise : le
      # preseed fichier (/cdrom/preseed.cfg) reste la source de verite.
      printf '#!/bin/sh\nexit 0\n' \
          > ./usr/lib/debian-installer-startup.d/S30initrd-preseed
      chmod 755 ./usr/lib/debian-installer-startup.d/S30initrd-preseed
      # La question de langue de localechooser est affichee AVANT que le
      # preseed fichier ne soit lu. On fixe le francais et on marque la
      # question vue, sans toucher au reste du preseed.
      [ -f ./usr/bin/localechooser ] \
          || { echo "ERREUR : localechooser absent de $CHEMIN_INITRD."; exit 1; }
      sed -i 's#db_input critical \$tpl_languagelist .*#db_set $tpl_languagelist fr\ndb_fset $tpl_languagelist seen true || true#' ./usr/bin/localechooser
      grep -q 'db_set \$tpl_languagelist fr' ./usr/bin/localechooser \
          || { echo "ERREUR : patch localechooser non applique."; exit 1; }
      sh -n ./usr/bin/localechooser \
          || { echo "ERREUR : localechooser invalide apres patch."; exit 1; }
      find . -print0 | cpio -o --null --format=newc --quiet 2>/dev/null \
          | gzip -9 > "$DOSSIER/initrd-new.gz"
    ) || { echo "ERREUR : repack de $CHEMIN_INITRD."; exit 1; }

    [ -s "$DOSSIER/initrd-new.gz" ] || { echo "ERREUR : repack vide ($CHEMIN_INITRD)."; exit 1; }
    MAP_INITRD+=( -map "$DOSSIER/initrd-new.gz" "$CHEMIN_INITRD" )
    echo "preseed.cfg injecte dans $CHEMIN_INITRD"
done

# Menus : BIOS (isolinux) + UEFI (grub) → aucune touche a appuyer.
# Le preseed est charge depuis /cdrom/preseed.cfg ; il reste aussi dans
# les deux initrds, mais le S30 de Debian 13 ne l'applique pas de facon
# fiable (erreur "Illegal number" constatee).
# La question de langue de localechooser est neutralisee dans les deux
# initrds (patch ci-dessus), donc preseed/file ne la rejoue plus.
# language/country/locale restent en secours sur la ligne noyau.
# console=tty0 SEUL : avec « console=tty0 console=ttyS0,... », le dernier
# gagne et /dev/console devient ttyS0. Sur un mini-PC sans port serie,
# l'interface de l'installateur ecrivait alors dans un peripherique
# inexistant -> ecran noir apres le menu (constate sur Lenovo M75q Tiny).
# nomodeset est ajoute au menu BIOS (voir plus bas) : sans firmware amdgpu,
# le KMS casse l'affichage sur les APU Raven Ridge.
GRUB_ARGS="auto=true priority=critical preseed/file=/cdrom/preseed.cfg language=fr country=FR locale=fr_FR.UTF-8 frontend=text console=tty0"
# BIOS : ecran VGA texte, aucun KMS (le plus robuste sur du materiel reel).
BIOS_ARGS="$GRUB_ARGS nomodeset"

# BIOS : le contenu des menus vit dans PLUSIEURS fichiers inclus
# (isolinux.cfg → menu.cfg → adtxt.cfg / gtk.cfg / ...). On extrait tout
# /isolinux et on reecrit toutes les lignes `append` de TOUS les .cfg.
rm -rf "$WORK/isolinux"
xorriso -osirrox on -indev "$ISO" -extract /isolinux "$WORK/isolinux" 2>/dev/null || true
[ -d "$WORK/isolinux" ] && chmod -R u+rwX "$WORK/isolinux" 2>/dev/null || true
MAP_ISOLINUX=()
if [ -d "$WORK/isolinux" ]; then
    # BIOS : le menu doit rester charge par vesamenu.c32. L'automatisme
    # vient de spkgtk.cfg, dont l'ontimeout est redirige vers installgui
    # (au lieu de l'installation vocale d'origine).
    if [ -f "$WORK/isolinux/isolinux.cfg" ]; then
        sed -i -E 's/^[[:space:]]*default[[:space:]].*/default vesamenu.c32/' "$WORK/isolinux/isolinux.cfg"
    else
        echo "ERREUR : isolinux.cfg absent de l'ISO source."
        exit 1
    fi
    for CFG in "$WORK/isolinux"/*.cfg; do
        [ -f "$CFG" ] || continue
        AVANT=$(md5sum "$CFG" | cut -d' ' -f1)
        # Debian inclut spkgtk.cfg en DERNIER : son `timeout 1` et son
        # `ontimeout ... speakup.synth=soft` remplacent le menu et lancent
        # l'installateur vocal meme sans touche. C'est la cause du demarrage
        # observe dans VirtualBox/QEMU ("Starting speech synthesis").
        case "$(basename "$CFG")" in
            spkgtk.cfg)
                # L'entree vocale reste disponible manuellement, mais son
                # ontimeout ne doit plus la lancer. On reprend la forme qui
                # fonctionnait deja (chemin du noyau direct, pas un label) en
                # supprimant speakup et en gardant le preseed.
                sed -i -E '/^[[:space:]]*(timeout|ontimeout|menu[[:space:]]+autoboot)[[:space:]]/d' "$CFG"
                # Initrd TEXTE (et non gtk) : le frontend graphique est le
                # premier a mourir quand le GPU n'est pas pilote (APU Raven
                # sans firmware) ; le texte s'affiche meme en VGA degrade.
                printf '\ntimeout 100\nontimeout /install.amd/vmlinuz vga=normal initrd=/install.amd/initrd.gz --- quiet\n' >> "$CFG"
                ;;
            spk.cfg)
                sed -i -E '/^[[:space:]]*(timeout|ontimeout|menu[[:space:]]+autoboot)[[:space:]]/d' "$CFG"
                ;;
            gtk.cfg)
                sed -i -E 's/^[[:space:]]*default[[:space:]].*/default installgui/' "$CFG"
                ;;
        esac
        # Les arguments d'automatisation doivent aller AVANT le separateur
        # ' --- ' (traite par libdebian-installer) : apres, ils sont ecartes.
        # Delimiteur '|' : la valeur contient des '/' (preseed/file=/preseed.cfg).
        sed -i -E "s/vga=788/vga=normal/g" "$CFG"
        if grep -q -- ' ---' "$CFG"; then
            sed -i -E "s| ---| $BIOS_ARGS ---|; s|^timeout .*|timeout 100|; s|^prompt .*|prompt 0|" "$CFG"
        else
            sed -i -E "s|^([[:space:]]*append[[:space:]]+.*)\$|\1 $BIOS_ARGS|; s|^timeout .*|timeout 100|; s|^prompt .*|prompt 0|" "$CFG"
        fi
        APRES=$(md5sum "$CFG" | cut -d' ' -f1)
        if [ "$AVANT" != "$APRES" ]; then
            MAP_ISOLINUX+=( -map "$CFG" "/isolinux/$(basename "$CFG")" )
        fi
    done
    # Garde-fou : l'ontimeout doit booter le noyau avec l'initrd TEXTE
    # (l'initrd GTK est le premier a mourir sans pilote graphique).
    if grep -R -nE '^[[:space:]]*ontimeout.*speakup' "$WORK/isolinux" >/dev/null; then
        echo "ERREUR : ontimeout accessibilite encore present dans le menu BIOS."
        grep -R -nE '^[[:space:]]*ontimeout.*speakup' "$WORK/isolinux" | head -5
        exit 1
    fi
    if ! grep -qE '^[[:space:]]*ontimeout[[:space:]]+/install\.amd/vmlinuz' "$WORK/isolinux/spkgtk.cfg"; then
        echo "ERREUR : ontimeout noyau absent de spkgtk.cfg."
        exit 1
    fi
    if ! grep -qE '^[[:space:]]*ontimeout.*initrd=/install\.amd/initrd\.gz' "$WORK/isolinux/spkgtk.cfg"; then
        echo "ERREUR : ontimeout sans initrd texte."
        exit 1
    fi
    if ! grep -qE '^[[:space:]]*default[[:space:]]+installgui[[:space:]]*$' "$WORK/isolinux/gtk.cfg"; then
        echo "ERREUR : l'entree BIOS installgui n'est pas la valeur par defaut."
        exit 1
    fi
    if ! grep -qE '^[[:space:]]*default[[:space:]]+vesamenu\.c32[[:space:]]*$' "$WORK/isolinux/isolinux.cfg"; then
        echo "ERREUR : isolinux.cfg ne charge pas vesamenu.c32."
        exit 1
    fi
fi

# UEFI : GRUB. Debian n'ecrit AUCUN "set timeout" dans grub.cfg — sans lui
# le menu peut attendre indefiniment : on l'injecte si absent.
# set default=0 : l'entree graphique automatique reste le choix explicite.
# Le preseed reste uniquement dans l'initrd ; voir le commentaire ci-dessus
# sur preseed/file et la question de langue.
xorriso -osirrox on -indev "$ISO" -extract /boot/grub/grub.cfg "$WORK/grub.cfg" 2>/dev/null || true
[ -f "$WORK/grub.cfg" ] && chmod u+w "$WORK/grub.cfg" 2>/dev/null || true
if [ -f "$WORK/grub.cfg" ]; then
    # Arguments AVANT ' --- ' (marqueur traite par libdebian-installer) ;
    # sinon apres ' --- ' le d-i les ecarte et l'installation repart en manuel.
    # Delimiteur '|' : la valeur contient des '/' (file=/preseed.cfg).
    # if/else : JAMAIS les deux (le duplicate apres ' --- ' n'est pas voulu).
    # vga=normal : mode VGA standard, evite l ecran noir dans VirtualBox/VMware
    sed -i -E "s/vga=788/vga=normal/g" "$WORK/grub.cfg"
    if grep -q -- ' ---' "$WORK/grub.cfg"; then
        sed -i -E "s| ---| $GRUB_ARGS ---|" "$WORK/grub.cfg"
    else
        sed -i -E "s,^([[:space:]]*linux(16|efi)?[[:space:]].*)\$,\\1 $GRUB_ARGS," "$WORK/grub.cfg"
    fi
    if grep -q '^set timeout=' "$WORK/grub.cfg"; then
        sed -i -E "s/^set timeout=.*/set timeout=10/; s/^set timeout_style=.*/set timeout_style=menu/" "$WORK/grub.cfg"
    else
        { printf 'set timeout=10\nset timeout_style=menu\n'; cat "$WORK/grub.cfg"; } > "$WORK/grub.cfg.new"
        mv "$WORK/grub.cfg.new" "$WORK/grub.cfg"
    fi
    if ! grep -q '^set default=' "$WORK/grub.cfg"; then
        sed -i '1i set default=0' "$WORK/grub.cfg"
    fi
fi
if [ -f "$WORK/grub.cfg" ]; then
    grep -q 'preseed/file=/cdrom/preseed.cfg' "$WORK/grub.cfg" \
        || { echo "ERREUR : preseed/file absent des arguments UEFI."; exit 1; }
    grep -q 'auto=true' "$WORK/grub.cfg" \
        || { echo "ERREUR : auto=true absent des arguments UEFI."; exit 1; }
fi
echo "Menus coupes + arguments automatiques injectes (BIOS + UEFI)."

# --- 6 bis. md5sum.txt : corriger les 3 fichiers que le build modifie ------
# Sans cela, l'entree « Verifier l'integrite du disque » de l'installateur
# signale trois faux positifs et ne sert plus a diagnostiquer une cle
# defectueuse (cas reel : libc6 .deb corrompu pendant debootstrap).
MD5_TXT="$WORK/md5sum.txt"
rm -f "$MD5_TXT"
xorriso -osirrox on -indev "$ISO" -extract /md5sum.txt "$MD5_TXT" 2>/dev/null || true
MAP_MD5=()
if [ -f "$MD5_TXT" ]; then
    chmod u+w "$MD5_TXT"
    for PAIR in \
        "$WORK/initrd-_install.amd_initrd.gz/initrd-new.gz:./install.amd/initrd.gz" \
        "$WORK/initrd-_install.amd_gtk_initrd.gz/initrd-new.gz:./install.amd/gtk/initrd.gz" \
        "$WORK/grub.cfg:./boot/grub/grub.cfg"
    do
        FICHIER="${PAIR%%:*}"
        CHEMIN="${PAIR#*:}"
        [ -f "$FICHIER" ] || continue
        H=$(md5sum "$FICHIER" | cut -d' ' -f1)
        sed -i -E "s|^[0-9a-f]{32}  ${CHEMIN//./\\.}$|$H  $CHEMIN|" "$MD5_TXT"
    done
    MAP_MD5=( -map "$MD5_TXT" /md5sum.txt )
    echo "md5sum.txt corrige (initrd x2 + grub.cfg) : le controle d'integrite devient fiable."
else
    echo "ATTENTION : md5sum.txt absent de l'ISO source."
fi

# ------------------------------------------------- 7. REGENERATION ISO
echo "=== 6/6 — Regeneration de l'ISO hybride ==="
ISO_DATE="${MILES_ISO_DATE:-$(date +%Y%m%d)}"
OUTISO="$OUTDIR/miles-debian13-autoinstall-$ISO_DATE.iso"
ISO_HASH_NAME="${MILES_ISO_HASH_NAME:-SHA256-ISO-SUMS}"
rm -f "$OUTISO"

XORRISO_ARGS=(
  -indev "$ISO"
  -outdev "$OUTISO"
  -boot_image any replay
  "${MAP_INITRD[@]}"
  -map "$WORK/files" /files
  -map "$PRESED" /preseed.cfg
)
if [ "${#MAP_MD5[@]}" -gt 0 ]; then
    XORRISO_ARGS+=( "${MAP_MD5[@]}" )
fi
if [ "${#MAP_ISOLINUX[@]}" -gt 0 ]; then
    XORRISO_ARGS+=( "${MAP_ISOLINUX[@]}" )
fi
[ -f "$WORK/grub.cfg" ]     && XORRISO_ARGS+=( -map "$WORK/grub.cfg" /boot/grub/grub.cfg )
# Journal COMPLET de xorriso (un `tail` precedent avait avalé le detail
# d'un SORRI) ; pas d'operande parasite apres les options.
xorriso "${XORRISO_ARGS[@]}" 2>&1 | tee "$WORK/xorriso.log"

[ -s "$OUTISO" ] || { echo "ERREUR : ISO de sortie absente."; exit 1; }

# Vérification finale : l'ISO de sortie est bien amorçable et contient tout.
echo "Verification de l'ISO produite ..."
xorriso -indev "$OUTISO" -find / -name preseed.cfg 2>/dev/null | grep -q preseed.cfg \
    || { echo "ERREUR : preseed.cfg absent de l'ISO de sortie."; exit 1; }
xorriso -indev "$OUTISO" -find / -name miles-source.tar.gz 2>/dev/null | grep -q miles-source.tar.gz \
    || { echo "ERREUR : payload absente de l'ISO de sortie."; exit 1; }
xorriso -indev "$OUTISO" -find / -name authorized_keys 2>/dev/null | grep -q authorized_keys \
    || { echo "ERREUR : cle SSH publique absente de l'ISO de sortie."; exit 1; }

# Vérification du menu BIOS dans l'ISO finale : l'installateur vocal ne doit
# plus pouvoir voler le démarrage automatique.
rm -f "$WORK/verify-spkgtk.cfg" "$WORK/verify-gtk.cfg" "$WORK/verify-isolinux.cfg"
xorriso -osirrox on -indev "$OUTISO" -extract /isolinux/spkgtk.cfg "$WORK/verify-spkgtk.cfg" 2>/dev/null \
    || { echo "ERREUR : spkgtk.cfg absent de l'ISO de sortie."; exit 1; }
xorriso -osirrox on -indev "$OUTISO" -extract /isolinux/gtk.cfg "$WORK/verify-gtk.cfg" 2>/dev/null \
    || { echo "ERREUR : gtk.cfg absent de l'ISO de sortie."; exit 1; }
xorriso -osirrox on -indev "$OUTISO" -extract /isolinux/isolinux.cfg "$WORK/verify-isolinux.cfg" 2>/dev/null \
    || { echo "ERREUR : isolinux.cfg absent de l'ISO de sortie."; exit 1; }
if grep -qE '^[[:space:]]*ontimeout.*speakup' "$WORK/verify-spkgtk.cfg"; then
    echo "ERREUR : ontimeout accessibilite encore present dans l'ISO."
    exit 1
fi
grep -qE '^[[:space:]]*ontimeout[[:space:]]+/install\.amd/vmlinuz' "$WORK/verify-spkgtk.cfg" \
    || { echo "ERREUR : ontimeout noyau absent de l'ISO."; exit 1; }
grep -qE '^[[:space:]]*ontimeout.*initrd=/install\.amd/initrd\.gz' "$WORK/verify-spkgtk.cfg" \
    || { echo "ERREUR : ontimeout sans initrd TEXTE dans l'ISO."; exit 1; }
if grep -qE '^[[:space:]]*ontimeout.*gtk/initrd\.gz' "$WORK/verify-spkgtk.cfg"; then
    echo "ERREUR : ontimeout pointe encore sur l'initrd graphique."
    exit 1
fi
grep -qE '^[[:space:]]*default[[:space:]]+vesamenu\.c32[[:space:]]*$' "$WORK/verify-isolinux.cfg" \
    || { echo "ERREUR : isolinux.cfg ne charge pas vesamenu.c32."; exit 1; }
grep -q 'console=tty0' "$WORK/verify-gtk.cfg" \
    || { echo "ERREUR : console=tty0 absent des arguments BIOS."; exit 1; }
# Regression grave constatee sur M75q Tiny : un console=ttyS0 en dernier
# detourne /dev/console vers un port serie inexistant (ecran noir).
if grep -q 'console=ttyS0' "$WORK/verify-gtk.cfg" || \
   { [ -f "$WORK/grub.cfg" ] && grep -q 'console=ttyS0' "$WORK/grub.cfg"; }; then
    echo "ERREUR : console=ttyS0 encore present dans les menus (ecran noir sur machine sans port serie)."
    exit 1
fi
grep -q 'nomodeset' "$WORK/verify-gtk.cfg" \
    || { echo "ERREUR : nomodeset absent des arguments BIOS."; exit 1; }
grep -q 'language=fr' "$WORK/verify-gtk.cfg" \
    || { echo "ERREUR : langue fr absente des arguments noyau BIOS."; exit 1; }
grep -q 'preseed/file=/cdrom/preseed.cfg' "$WORK/verify-gtk.cfg" \
    || { echo "ERREUR : preseed/file absent des arguments noyau BIOS."; exit 1; }
echo "Menu BIOS verifie : initrd texte sans speakup, console=tty0 seule (aucun ttyS0), nomodeset, langue fr, preseed fichier."

# Verification du md5sum.txt embarque : il doit annoncer les nouveaux initrd,
# sinon le controle d'integrite du disque mentirait.
rm -f "$WORK/verify-md5.txt"
xorriso -osirrox on -indev "$OUTISO" -extract /md5sum.txt "$WORK/verify-md5.txt" 2>/dev/null || true
if [ -f "$WORK/verify-md5.txt" ]; then
    M1=$(md5sum "$WORK/initrd-_install.amd_initrd.gz/initrd-new.gz" | cut -d' ' -f1)
    M2=$(md5sum "$WORK/initrd-_install.amd_gtk_initrd.gz/initrd-new.gz" | cut -d' ' -f1)
    grep -q "^$M1  ./install.amd/initrd.gz$" "$WORK/verify-md5.txt" \
        || { echo "ERREUR : md5sum.txt ne correspond pas a l'initrd texte."; exit 1; }
    grep -q "^$M2  ./install.amd/gtk/initrd.gz$" "$WORK/verify-md5.txt" \
        || { echo "ERREUR : md5sum.txt ne correspond pas a l'initrd graphique."; exit 1; }
    echo "md5sum.txt verifie dans l'ISO de sortie (initrd texte + graphique)."
fi

( cd "$OUTDIR" && sha256sum "$(basename "$OUTISO")" > "$ISO_HASH_NAME" )
echo
echo "=============================================================="
echo "ISO PRETE : $OUTISO"
echo "Taille    : $(du -h "$OUTISO" | cut -f1)"
echo "SHA256    : $(cut -d' ' -f1 "$OUTDIR/$ISO_HASH_NAME")"
echo "--------------------------------------------------------------"
mkdir -p "$REPO_ROOT/releases"
cp -f "$OUTISO" "$REPO_ROOT/releases/"
cp -f "$OUTDIR/$ISO_HASH_NAME" "$REPO_ROOT/releases/$ISO_HASH_NAME"
echo "Copie vers Windows : OK"
echo "Suite : ecrire sur la cle USB avec Rufus (voir README.md),"
echo "puis TEST VirtualBox AVANT de la brancher sur le mini-PC."
echo "=============================================================="
