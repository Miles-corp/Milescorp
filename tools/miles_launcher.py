#!/usr/bin/env python3
"""Lanceur robuste de Miles Updates.

Le raccourci Bureau pointe sur ce lanceur (via pythonw.exe) au lieu de lancer
directement l'application : toute erreur de démarrage est écrite dans
%LOCALAPPDATA%\\MilesUpdates\\launch.log et affichée dans une boîte de dialogue,
au lieu de disparaître silencieusement sans console.
"""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

APP_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MilesUpdates"
LOG_PATH = APP_DIR / "launch.log"


def _log(message: str) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except OSError:
        pass


def _notify(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, message[:3000], "Miles Updates", 0x10)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    if "--tk" in sys.argv:
        os.environ["MILES_UI"] = "tk"
        sys.argv = [arg for arg in sys.argv if arg != "--tk"]
    _log(
        "Démarrage — Python {} ({}){}".format(
            sys.version.split()[0],
            sys.executable,
            " [mode secours Tkinter]" if os.environ.get("MILES_UI", "").strip().lower() == "tk" else "",
        )
    )
    try:
        import miles_updates_console as console

        code = int(console.main() or 0)
        _log(f"Fermeture normale (code {code}).")
        return code
    except BaseException as exc:  # noqa: BLE001
        detail = traceback.format_exc()
        _log("ERREUR DE DÉMARRAGE :\n" + detail)
        _notify(
            "Miles Updates n'a pas pu démarrer.\n\n"
            f"{type(exc).__name__}: {exc}\n\n"
            f"Le détail a été enregistré dans :\n{LOG_PATH}\n\n"
            "Vérifiez que Python 3.12+ avec Tkinter est installé, "
            "puis relancez « Installer Miles Updates.cmd »."
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
