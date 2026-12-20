#!/usr/bin/env python3
"""Exécute pytest et archive la sortie avec date et commit (preuve de test)."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    extra = argv[1:]
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        ).stdout.strip() or "inconnu"
    except Exception:  # noqa: BLE001
        commit = "inconnu"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = ROOT / "logs" / "tests"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / f"pytest-{stamp}-{commit}.log"
    command = [sys.executable, "-m", "pytest", "-q", *extra]
    started = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    proc = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    finished = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    content = (
        f"# Commande : {' '.join(command)}\n"
        f"# Commit : {commit}\n"
        f"# Début : {started}\n"
        f"# Fin : {finished}\n"
        f"# Code retour : {proc.returncode}\n\n"
        f"{proc.stdout}\n{proc.stderr}"
    )
    log_path.write_text(content, encoding="utf-8")
    tail = "\n".join(proc.stdout.strip().splitlines()[-4:])
    print(tail)
    print(f"Preuve enregistrée : {log_path}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
