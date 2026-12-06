#!/usr/bin/env python3
"""Démarre l'ISO d'installation en QEMU et capture l'écran.

Usage : test-boot.py <iso> <bios|uefi> [secondes]

Vérifie que l'installateur AFFICHE quelque chose (la régression constatée
sur le M75q était un écran noir après le menu). La capture est convertie en
PNG sans dépendance externe (PPM -> PNG via zlib).
"""
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import zlib


def ppm_to_png(ppm_path, png_path):
    data = open(ppm_path, 'rb').read()
    parts = data.split(b'\n', 3)
    if parts[0] != b'P6':
        raise SystemExit('format inattendu : %r' % parts[0])
    w, h = map(int, parts[1].split())
    if int(parts[2]) != 255:
        raise SystemExit('profondeur inattendue')
    rgb = parts[3]

    raw = bytearray()
    for y in range(h):
        raw += b'\x00'
        raw += rgb[y * w * 3:(y + 1) * w * 3]

    def chunk(tag, payload):
        return (struct.pack('>I', len(payload)) + tag + payload
                + struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF))

    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(bytes(raw), 6))
    png += chunk(b'IEND', b'')
    with open(png_path, 'wb') as f:
        f.write(png)


def main():
    iso = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else 'bios'
    secs = int(sys.argv[3]) if len(sys.argv) > 3 else 90
    out = '/root/qtest-install'
    os.makedirs(out, exist_ok=True)
    mon = '/tmp/miles-inst-mon.sock'
    try:
        os.unlink(mon)
    except FileNotFoundError:
        pass
    png = os.path.join(out, 'boot-%s.png' % mode)
    ppm = png + '.ppm'
    for p in (png, ppm):
        if os.path.exists(p):
            os.unlink(p)

    cmd = ['qemu-system-x86_64', '-m', '2048', '-smp', '2',
           '-display', 'none', '-vga', 'std',
           '-boot', 'd',
           '-monitor', 'unix:%s,server=on,wait=off' % mon,
           '-netdev', 'user,id=n0', '-device', 'virtio-net-pci,netdev=n0',
           '-cdrom', iso]
    if mode == 'uefi':
        varsf = os.path.join(out, 'OVMF_VARS.fd')
        shutil.copy('/usr/share/OVMF/OVMF_VARS_4M.fd', varsf)
        cmd += ['-drive', 'if=pflash,format=raw,unit=0,readonly=on,'
                          'file=/usr/share/OVMF/OVMF_CODE_4M.fd',
                '-drive', 'if=pflash,format=raw,unit=1,file=%s' % varsf]

    log = os.path.join(out, 'qemu-%s.out' % mode)
    p = subprocess.Popen(cmd, stdout=open(log, 'w'), stderr=subprocess.STDOUT)
    print('pid %d | mode %s | attente %d s' % (p.pid, mode, secs))
    time.sleep(3)
    s = socket.socket(socket.AF_UNIX)
    s.connect(mon)
    s.settimeout(10)
    time.sleep(secs)
    s.sendall(('screendump %s\n' % ppm).encode())
    time.sleep(3)
    s.sendall(b'quit\n')
    time.sleep(2)
    if p.poll() is None:
        p.kill()
    if not os.path.exists(ppm):
        raise SystemExit('capture absente : %s' % log)
    ppm_to_png(ppm, png)
    print('capture : %s (%d octets)' % (png, os.path.getsize(png)))


if __name__ == '__main__':
    main()
