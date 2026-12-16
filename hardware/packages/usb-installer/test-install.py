#!/usr/bin/env python3
"""Test réel de l'ISO d'installation : install sans touche, premier boot, contrôles.

Usage : test-install.py <iso> [--keep]

Étapes :
  1. disque virtuel neuf (24 Go) + démarrage de l'ISO en BIOS (comme le M75q) ;
  2. attente de la fin de l'installation (QEMU sort au reboot, -no-reboot) ;
  3. démarrage du système installé avec redirection SSH (2222 -> 22) ;
  4. attente du provisionnement MILES, puis contrôles par SSH (clé seulement).
"""
import os
import shutil
import socket
import subprocess
import sys
import time

ISO = sys.argv[1]
KEEP = '--keep' in sys.argv
OUT = '/root/qtest-install'
DISK_SIZE = os.environ.get('MILES_TEST_DISK_SIZE', '128G')
DISK = os.path.join(OUT, 'disk.qcow2')
KEY = '/mnt/c/Users/StanC/Desktop/Milescorp/releases/miles-box_ed25519'
# sur /mnt/c (drvfs) les droits sont 0777 : OpenSSH refuse une cle privee
# trop ouverte -> copie locale en 0600.
KEY_LOCAL = '/root/.ssh/miles-box_ed25519'
LOGDIR = os.path.join(OUT, 'logs')
os.makedirs(LOGDIR, exist_ok=True)
os.makedirs('/root/.ssh', mode=0o700, exist_ok=True)
shutil.copy(KEY, KEY_LOCAL)
os.chmod(KEY_LOCAL, 0o600)


def run(cmd, log, timeout=None):
    with open(os.path.join(LOGDIR, log), 'a') as f:
        f.write('\n$ ' + ' '.join(cmd) + '\n')
        f.flush()
        return subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)


def free_port(port=2222):
    s = socket.socket()
    try:
        s.bind(('127.0.0.1', port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def ssh(cmd, timeout=60):
    try:
        return subprocess.run(
            ['ssh', '-i', KEY_LOCAL, '-p', '2222',
             '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
             '-o', 'ConnectTimeout=10', '-o', 'BatchMode=yes',
             'miles@127.0.0.1', cmd],
            capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(['ssh'], 124, '', 'timeout ssh')


def main():
    # --- 1. disque neuf ---
    if os.path.exists(DISK):
        os.unlink(DISK)
    run(['qemu-img', 'create', '-f', 'qcow2', DISK, DISK_SIZE], 'installer.log')
    print('disque :', DISK, DISK_SIZE)

    # --- 2. installation ---
    cmd = ['qemu-system-x86_64', '-m', '2048', '-smp', '2',
           '-display', 'none', '-vga', 'std', '-no-reboot',
           '-netdev', 'user,id=n0', '-device', 'virtio-net-pci,netdev=n0',
           '-drive', 'file=%s,if=virtio,format=qcow2' % DISK,
           '-cdrom', ISO]
    p = subprocess.Popen(cmd, stdout=open(os.path.join(LOGDIR, 'qemu-install.out'), 'w'),
                         stderr=subprocess.STDOUT)
    print('installation en cours (pid %d) — attente de la fin (max 60 min)' % p.pid)
    t0 = time.time()
    while time.time() - t0 < 3600:
        if p.poll() is not None:
            break
        time.sleep(10)
    if p.poll() is None:
        p.kill()
        raise SystemExit('ECHEC : installation non terminee en 60 min')
    print('installation terminee en %d s (code %s)' % (time.time() - t0, p.returncode))

    # --- 3. premier boot par SSH ---
    if not free_port(2222):
        raise SystemExit('port 2222 deja utilise')
    cmd = ['qemu-system-x86_64', '-m', '2048', '-smp', '2',
           '-display', 'none', '-vga', 'std',
           '-netdev', 'user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22',
           '-device', 'virtio-net-pci,netdev=n0',
           '-drive', 'file=%s,if=virtio,format=qcow2' % DISK,
           '-monitor', 'unix:/tmp/miles-firstboot-mon.sock,server=on,wait=off']
    p = subprocess.Popen(cmd, stdout=open(os.path.join(LOGDIR, 'qemu-firstboot.out'), 'w'),
                         stderr=subprocess.STDOUT)
    print('premier boot (pid %d) — attente de SSH' % p.pid)

    ok = False
    for _ in range(60):
        time.sleep(5)
        r = ssh('echo OK', timeout=20)
        if r.returncode == 0 and 'OK' in r.stdout:
            ok = True
            break
    if not ok:
        p.kill()
        raise SystemExit('ECHEC : SSH injoignable (cle refuse ou sshd absent)')
    print('SSH par cle : OK')

    # --- 4. attente du provisionnement ---
    for _ in range(150):
        r = ssh('test -f /var/lib/miles-data/system/miles-provision.done && echo DONE', timeout=90)
        if 'DONE' in r.stdout:
            print('provisionnement termine')
            break
        time.sleep(10)
    else:
        print('ATTENTION : provision non terminee, poursuite des controles')

    # --- 5. contrôles ---
    checks = {
        'hostname/host': 'hostname',
        'cmdline': 'cat /proc/cmdline',
        'root-rw': 'findmnt -nro OPTIONS /',
        'no-ttyS0-grub': "grep -R 'console=ttyS0' /etc/default/grub /boot/grub/grub.cfg || echo AUCUN",
        'firmware-amd': "dpkg -l firmware-amd-graphics 2>/dev/null | tail -1 | awk '{print $1, $2, $3}'",
        'system-version': 'cat /etc/miles-system-version',
        'partitions': "lsblk -o NAME,PARTN,SIZE,FSTYPE,PARTLABEL,MOUNTPOINTS",
        'ab-configured': 'ls -l /var/lib/miles-data/system/miles-ab-configured 2>&1; rauc status 2>&1 | head -20',
        'services': 'systemctl is-active miles miles-companion rauc miles-ab-health miles-ab-controller',
        'auto-timer': 'systemctl is-enabled miles-ab-auto.timer; systemctl is-active miles-ab-auto.timer',
        'failed': 'systemctl --failed --no-legend | wc -l',
        'http8080': "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/ ; echo",
        'http8787': "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8787/ ; echo",
        'ssh-password': "grep -h PasswordAuthentication /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf 2>/dev/null | tr '\\n' ' '",
        'ssh-root': "grep -h PermitRootLogin /etc/ssh/sshd_config.d/*.conf 2>/dev/null | tr '\\n' ' '",
        'authorized': 'wc -l < ~/.ssh/authorized_keys',
        'env': "grep -v '^#' /opt/Milescorp/.env | sed 's/=.*/=<masque>/'",
        'provision': 'cat /var/lib/miles-data/system/miles-provision.done 2>/dev/null; tail -5 /var/log/miles-provision.log',
        'late': 'tail -3 /var/log/miles-late.log',
        'boot': 'uptime -p',
    }
    print('\n=== CONTROLES ===')
    for name, c in checks.items():
        try:
            r = ssh(c, timeout=45)
            print('--- %s ---' % name)
            print((r.stdout + r.stderr).strip()[:800])
        except subprocess.TimeoutExpired:
            print('--- %s --- TIMEOUT' % name)

    # capture de l'ecran (verifie qu'il n'est pas noir)
    try:
        s = socket.socket(socket.AF_UNIX)
        s.connect('/tmp/miles-firstboot-mon.sock')
        s.settimeout(10)
        time.sleep(1)
        s.sendall(b'screendump %s/console.ppm\n' % OUT.encode())
        time.sleep(2)
        s.close()
        print('\ncapture console : %s/console.ppm' % OUT)
    except OSError as e:
        print('capture impossible :', e)

    if not KEEP:
        s2 = socket.socket(socket.AF_UNIX)
        try:
            s2.connect('/tmp/miles-firstboot-mon.sock')
            s2.sendall(b'quit\n')
        finally:
            s2.close()
        time.sleep(2)
    if p.poll() is None:
        p.kill()
    print('\ntermine.')


if __name__ == '__main__':
    main()
