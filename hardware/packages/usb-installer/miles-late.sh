#!/bin/sh
# MILES — script late_command (1er passage de l'installateur Debian).
#
# Environnement volontairement POSIX : l'installateur Debian ne fournit ni
# bash ni /usr/bin/env+bash (busybox ash uniquement). Ne pas reintroduire
# de shebang bash ni de bashismes (verifies par checkbashisms).
#
# Contrat : s'exécute dans l'environnement de l'installateur, /target monté.
# - copie la payload + le script de provision + l'unité systemd ;
# - active miles-provision.service au 1er boot (symlink manuel, pas de
#   systemctl dans le chroot) ;
# - installe la cle SSH publique et force « cle uniquement » (pas de mot de
#   passe, root interdit) ;
# - journalise tout dans /target/var/log/miles-late.log ;
# - crée le marqueur /target/var/lib/miles-late-ran (preuve d'exécution).
#
# Ce script est embarqué dans l'ISO à /files/miles-late.sh et appelé par
# preseed/late_command. Il ne dépend d'aucune variable d'environnement.

set -u

LOG=/target/var/log/miles-late.log
MARK=/target/var/lib/miles-late-ran
mkdir -p /target/var/log /target/var/lib /target/opt/miles-install /target/usr/local/sbin
: > "$LOG"
exec 3>"$LOG"

echo "=== miles-late.sh debut $(date '+%Y-%m-%d %H:%M:%S') ===" >&3

# 1. Trouver la clé d'installation (montée sur l'un de ces chemins)
FOUND=""
for CANDIDAT in /cdrom /target/media/cdrom0 /media/cdrom0 /media/cdrom /cdrom; do
    if [ -f "$CANDIDAT/files/miles-provision.sh" ]; then
        FOUND="$CANDIDAT"
        break
    fi
done
echo "CD=$FOUND" >&3

if [ -z "$FOUND" ]; then
    echo "ERREUR : payload introuvable sur la cle d'installation" >&3
    date '+%Y-%m-%d %H:%M:%S' > "$MARK"
    echo "ERREUR" > "$MARK"
    exit 0
fi

# 2. Copier la payload, le script de provision et l'unité systemd
cp "$FOUND/files/miles-provision.sh" /target/usr/local/sbin/miles-provision 2>&3
cp "$FOUND/files/miles-provision.service" /target/etc/systemd/system/miles-provision.service 2>&3
cp "$FOUND/files/miles-source.tar.gz" /target/opt/miles-install/miles-source.tar.gz 2>&3
if [ -f "$FOUND/files/admin-hash" ]; then
    cp "$FOUND/files/admin-hash" /target/opt/miles-install/admin-hash 2>&3
    chmod 600 /target/opt/miles-install/admin-hash
    echo "hash du premier administrateur copie" >&3
fi
if [ -f "$FOUND/files/box-identity.json" ]; then
    cp "$FOUND/files/box-identity.json" /target/opt/miles-install/box-identity.json 2>&3
    chmod 600 /target/opt/miles-install/box-identity.json
    echo "identite de la box copiee" >&3
fi
if [ -f "$FOUND/files/ngrok" ]; then
    cp "$FOUND/files/ngrok" /target/opt/miles-install/ngrok 2>&3
    chmod 755 /target/opt/miles-install/ngrok
    echo "binaire ngrok copie" >&3
else
    echo "ATTENTION : ngrok absent (tunnel public indisponible)" >&3
fi
if [ -f "$FOUND/files/cloudflared" ]; then
    cp "$FOUND/files/cloudflared" /target/opt/miles-install/cloudflared 2>&3
    chmod 755 /target/opt/miles-install/cloudflared
    echo "binaire cloudflared copie" >&3
else
    echo "ATTENTION : cloudflared absent (tunnel Cloudflare indisponible)" >&3
fi
if [ -f "$FOUND/files/miles-api-0.2.0-M048.2-A-amd64.tar.gz" ]; then
    cp "$FOUND/files/miles-api-0.2.0-M048.2-A-amd64.tar.gz" \
        /target/opt/miles-install/miles-api-0.2.0-M048.2-A-amd64.tar.gz 2>&3
    chmod 600 /target/opt/miles-install/miles-api-0.2.0-M048.2-A-amd64.tar.gz
    echo "paquet MILES_API M048.2-A copie" >&3
else
    echo "ERREUR : paquet MILES_API M048.2-A absent de la cle d'installation" >&3
fi
chmod 755 /target/usr/local/sbin/miles-provision
chmod 644 /target/etc/systemd/system/miles-provision.service
echo "payload + script + service copies" >&3

# 2 bis. Acces SSH par cle uniquement (aucun mot de passe, aucun root).
# La cle publique est embarquee dans l'ISO a /files/authorized_keys par
# build-iso.sh (paire generee localement, jamais committee).
if [ -f "$FOUND/files/authorized_keys" ]; then
    mkdir -p /target/home/miles/.ssh
    cp "$FOUND/files/authorized_keys" /target/home/miles/.ssh/authorized_keys
    chmod 700 /target/home/miles/.ssh
    chmod 600 /target/home/miles/.ssh/authorized_keys
    chown -R 1000:1000 /target/home/miles/.ssh 2>/dev/null || true
    echo "authorized_keys installe pour miles" >&3
else
    echo "ATTENTION : authorized_keys absent de la cle d'installation" >&3
fi
mkdir -p /target/etc/ssh/sshd_config.d
cat > /target/etc/ssh/sshd_config.d/10-miles.conf <<'SSHD'
# MILES — acces distant par cle uniquement (aucun mot de passe).
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowUsers miles
SSHD
chmod 644 /target/etc/ssh/sshd_config.d/10-miles.conf
echo "sshd : cle uniquement, root interdit" >&3

# 2 ter. Clavier francais AZERTY des le premier boot.
# Le preseed configure l'installateur, mais certains systemes installes
# conservent un keymap US. On ecrit la configuration dans /target :
# console-setup et systemd-vconsole-setup l'appliquent au demarrage.
mkdir -p /target/etc/default /target/etc
cat > /target/etc/default/keyboard <<'KEYBOARD'
# MILES - clavier francais AZERTY (installe automatiquement).
XKBMODEL="pc105"
XKBLAYOUT="fr"
XKBVARIANT=""
XKBOPTIONS=""
BACKSPACE="guess"
KEYBOARD
chmod 644 /target/etc/default/keyboard
cat > /target/etc/vconsole.conf <<'VCONSOLE'
# MILES - keymap console francais.
KEYMAP=fr
VCONSOLE
chmod 644 /target/etc/vconsole.conf
# Unite appliquee a CHAQUE boot, pas seulement au premier : si un paquet
# ou un service reecrit la configuration, le clavier reste AZERTY.
cat > /target/etc/systemd/system/miles-keyboard.service <<'KEYBOARD_UNIT'
[Unit]
Description=MILES - clavier francais AZERTY
After=local-fs.target systemd-vconsole-setup.service
Before=getty@tty1.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'loadkeys fr 2>/dev/null || true; setupcon --force 2>/dev/null || true; localectl set-x11-keymap fr pc105 2>/dev/null || true'

[Install]
WantedBy=multi-user.target
KEYBOARD_UNIT
chmod 644 /target/etc/systemd/system/miles-keyboard.service
mkdir -p /target/etc/systemd/system/multi-user.target.wants
ln -sf /etc/systemd/system/miles-keyboard.service \
    /target/etc/systemd/system/multi-user.target.wants/miles-keyboard.service
echo "service miles-keyboard actif a chaque boot" >&3

# 3. Activer miles-provision.service au 1er boot (symlink manuel)
mkdir -p /target/etc/systemd/system/multi-user.target.wants
ln -sf /etc/systemd/system/miles-provision.service \
    /target/etc/systemd/system/multi-user.target.wants/miles-provision.service
echo "miles-provision.service active au 1er boot" >&3

# 4. Ecoute SSH : toutes les interfaces, acces par cle uniquement
# (cf. 10-miles.conf). Aucune restriction ListenAddress n'est ajoutee.
if [ -f /target/etc/ssh/sshd_config ] && grep -q '^ListenAddress' /target/etc/ssh/sshd_config; then
    sed -i '/^ListenAddress/d' /target/etc/ssh/sshd_config
    echo "ListenAddress retire (ecoute toutes les interfaces)" >&3
fi

# 5. Marqueur de fin (preuve d'exécution)
date '+%Y-%m-%d %H:%M:%S' > "$MARK"
echo "OK" >> "$MARK"
echo "=== miles-late.sh fin ===" >&3

exit 0
