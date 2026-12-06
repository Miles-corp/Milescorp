#!/usr/bin/env python3
"""Démarre un disque DÉJÀ installé et exécute des commandes par SSH.

Usage : test-boot-installed.py <disk.qcow2> "commande 1" "commande 2" ...
"""
import os
import shutil
import socket
import subprocess
import sys
import time

DISK = sys.argv[1]
CMDS = sys.argv[2:]
KEY = '/mnt/c/Users/StanC/Desktop/Milescorp/releases/miles-box_ed25519'
KEY_LOCAL = '/root/.ssh/miles-box_ed25519'
os.makedirs('/root/.ssh', mode=0o700, exist_ok=True)
shutil.copy(KEY, KEY_LOCAL)
os.chmod(KEY_LOCAL, 0o600)

if not os.path.exists(DISK):
    raise SystemExit('disque absent : %s' % DISK)

p = subprocess.Popen(
    ['qemu-system-x86_64', '-m', '2048', '-smp', '2',
     '-display', 'none', '-vga', 'std',
     '-netdev', 'user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22',
     '-device', 'virtio-net-pci,netdev=n0',
     '-drive', 'file=%s,if=virtio,format=qcow2' % DISK],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print('qemu pid', p.pid)


def ssh(cmd, timeout=120):
    return subprocess.run(
        ['ssh', '-i', KEY_LOCAL, '-p', '2222',
         '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
         '-o', 'ConnectTimeout=10', '-o', 'BatchMode=yes',
         '-o', 'LogLevel=ERROR', 'miles@127.0.0.1', cmd],
        capture_output=True, text=True, timeout=timeout)


try:
    ok = False
    for _ in range(40):
        time.sleep(5)
        r = ssh('echo OK', timeout=15)
        if r.returncode == 0 and 'OK' in r.stdout:
            ok = True
            break
    if not ok:
        raise SystemExit('SSH injoignable')
    print('SSH OK')
    for c in CMDS:
        print('\n$ %s' % c)
        r = ssh(c, timeout=300)
        print((r.stdout + r.stderr).strip()[:4000])
finally:
    p.kill()
    print('\nqemu arrete')
