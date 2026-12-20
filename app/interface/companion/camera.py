"""Caméra du Companion : configuration, clips et cycle de vie du worker.

Confidentialité par défaut : la caméra est **désactivée** tant qu'un
administrateur ne l'a pas activée explicitement. Les clips (vidéo + audio)
sont stockés localement sur la partition persistante, conservés 3 jours par
défaut (modifiable), accessibles aux comptes connectés du Companion et
téléchargeables ; aucun lien public n'est créé.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

CLIP_ID_RE = re.compile(r"^[a-f0-9]{8,32}$")
SENSITIVITIES = ("low", "medium", "high")
DEFAULT_CONFIG = {
    "enabled": False,
    "retention_days": 3,
    "sensitivity": "medium",
    "audio_enabled": True,
    "device": 0,
    "clip_seconds": 10,
    "live_port": 8791,
}


class CameraError(RuntimeError):
    """Erreur caméra, message sûr pour l'utilisateur."""


def camera_dir() -> Path:
    raw = os.environ.get("MILES_CAMERA_DIR", "").strip()
    if raw:
        return Path(raw)
    box = Path("/var/lib/miles-data/miles/camera")
    if box.is_dir():
        return box
    return Path(__file__).resolve().parents[2] / "data" / "camera"


def _paths() -> dict[str, Path]:
    base = camera_dir()
    return {
        "base": base,
        "config": base / "config.json",
        "clips": base / "clips",
        "status": base / "status.json",
        "pid": base / "worker.pid",
        "log": base / "worker.log",
        "venv_python": base / "venv" / "bin" / "python",
        "worker": Path(__file__).resolve().parent / "camera_worker.py",
    }


def load_config() -> dict[str, Any]:
    path = _paths()["config"]
    config = dict(DEFAULT_CONFIG)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in DEFAULT_CONFIG:
                if key in raw:
                    config[key] = raw[key]
    except (OSError, ValueError):
        pass
    config["enabled"] = bool(config.get("enabled", False))
    config["audio_enabled"] = bool(config.get("audio_enabled", True))
    try:
        config["retention_days"] = max(1, min(30, int(config.get("retention_days", 3))))
    except (TypeError, ValueError):
        config["retention_days"] = 3
    if config.get("sensitivity") not in SENSITIVITIES:
        config["sensitivity"] = "medium"
    try:
        config["device"] = max(0, int(config.get("device", 0)))
        config["clip_seconds"] = max(3, min(60, int(config.get("clip_seconds", 10))))
        config["live_port"] = max(1024, min(65535, int(config.get("live_port", 8791))))
    except (TypeError, ValueError):
        config.update({k: DEFAULT_CONFIG[k] for k in ("device", "clip_seconds", "live_port")})
    return config


def _save_config(config: dict[str, Any]) -> None:
    paths = _paths()
    paths["base"].mkdir(parents=True, exist_ok=True)
    temp = paths["config"].with_name("config.json.tmp")
    temp.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, paths["config"])


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_pid() -> int:
    try:
        return int(_paths()["pid"].read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0


def worker_alive() -> bool:
    return _pid_alive(_read_pid())


def dependencies_available() -> bool:
    paths = _paths()
    return paths["venv_python"].is_file() and paths["worker"].is_file()


def _read_status() -> dict[str, Any]:
    try:
        data = json.loads(_paths()["status"].read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def start_worker() -> bool:
    paths = _paths()
    if worker_alive():
        return True
    if not dependencies_available():
        raise CameraError("Moteur caméra non installé sur la box.")
    paths["base"].mkdir(parents=True, exist_ok=True)
    paths["clips"].mkdir(parents=True, exist_ok=True)
    log = open(paths["log"], "ab")
    try:
        proc = subprocess.Popen(
            [
                str(paths["venv_python"]),
                str(paths["worker"]),
                "--dir",
                str(paths["base"]),
            ],
            stdout=log,
            stderr=log,
            stdin=subprocess.DEVNULL,
            start_new_session=(os.name != "nt"),
            close_fds=True,
        )
    except OSError as exc:
        log.close()
        raise CameraError("Impossible de démarrer la caméra.") from exc
    finally:
        try:
            log.close()
        except Exception:  # noqa: BLE001
            pass
    paths["pid"].write_text(str(proc.pid) + "\n", encoding="utf-8")
    time.sleep(0.4)
    return True


def stop_worker() -> bool:
    paths = _paths()
    pid = _read_pid()
    if _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        deadline = time.time() + 5.0
        while time.time() < deadline and _pid_alive(pid):
            time.sleep(0.1)
        if _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    try:
        paths["pid"].unlink()
    except OSError:
        pass
    try:
        paths["status"].unlink()
    except OSError:
        pass
    return True


def cleanup_expired(retention_days: Optional[int] = None) -> int:
    config = load_config()
    days = int(retention_days if retention_days is not None else config["retention_days"])
    cutoff = time.time() - max(1, min(30, days)) * 86400
    clips_dir = _paths()["clips"]
    removed = 0
    if not clips_dir.is_dir():
        return 0
    for meta_path in clips_dir.glob("*.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            started = float(meta.get("started_at") or meta_path.stat().st_mtime)
        except (OSError, ValueError, TypeError):
            started = meta_path.stat().st_mtime
        if started >= cutoff:
            continue
        clip_id = meta_path.stem
        for suffix in (".json", ".mp4", ".wav", ".tmp"):
            try:
                (clips_dir / (clip_id + suffix)).unlink()
            except OSError:
                pass
        removed += 1
    return removed


def list_clips() -> list[dict[str, Any]]:
    clips_dir = _paths()["clips"]
    if not clips_dir.is_dir():
        return []
    clips: list[dict[str, Any]] = []
    for meta_path in clips_dir.glob("*.json"):
        clip_id = meta_path.stem
        if not CLIP_ID_RE.fullmatch(clip_id):
            continue
        video = clips_dir / f"{clip_id}.mp4"
        if not video.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict):
            continue
        clips.append(
            {
                "id": clip_id,
                "started_at": meta.get("started_at"),
                "created_at": meta.get("created_at") or "",
                "duration": meta.get("duration") or 0,
                "size": video.stat().st_size,
                "audio": bool(meta.get("audio", False)),
                "trigger": str(meta.get("trigger") or "motion"),
            }
        )
    clips.sort(key=lambda item: float(item.get("started_at") or 0), reverse=True)
    return clips


def get_clip(clip_id: str) -> Optional[tuple[Path, dict[str, Any]]]:
    if not CLIP_ID_RE.fullmatch(str(clip_id or "")):
        return None
    clips_dir = _paths()["clips"]
    video = clips_dir / f"{clip_id}.mp4"
    meta_path = clips_dir / f"{clip_id}.json"
    if not video.is_file() or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return video, meta if isinstance(meta, dict) else {}


def delete_clip(clip_id: str) -> bool:
    if not CLIP_ID_RE.fullmatch(str(clip_id or "")):
        return False
    clips_dir = _paths()["clips"]
    removed = False
    for suffix in (".json", ".mp4", ".wav"):
        try:
            (clips_dir / (clip_id + suffix)).unlink()
            removed = True
        except OSError:
            pass
    return removed


def status() -> dict[str, Any]:
    config = load_config()
    runtime = _read_status()
    clips = list_clips()
    storage = sum(int(clip.get("size") or 0) for clip in clips)
    running = worker_alive()
    return {
        "enabled": bool(config["enabled"]),
        "running": running,
        "recording": bool(runtime.get("recording")) if running else False,
        "live_ready": bool(running and runtime.get("live_port")),
        "live_port": int(runtime.get("live_port") or config["live_port"]),
        "retention_days": int(config["retention_days"]),
        "sensitivity": str(config["sensitivity"]),
        "audio_enabled": bool(config["audio_enabled"]),
        "clip_seconds": int(config["clip_seconds"]),
        "device": int(config["device"]),
        "clip_count": len(clips),
        "storage_bytes": storage,
        "last_motion_at": runtime.get("last_motion_at"),
        "available": dependencies_available(),
        "privacy": "opt-in explicite ; LED et indicateur Companion actifs ; aucun lien public",
    }


def update_settings(data: dict[str, Any]) -> dict[str, Any]:
    config = load_config()
    if "enabled" in data:
        config["enabled"] = bool(data["enabled"])
    if "retention_days" in data:
        try:
            config["retention_days"] = max(1, min(30, int(data["retention_days"])))
        except (TypeError, ValueError) as exc:
            raise CameraError("Durée de rétention invalide (1 à 30 jours).") from exc
    if "sensitivity" in data:
        value = str(data["sensitivity"] or "").lower()
        if value not in SENSITIVITIES:
            raise CameraError("Sensibilité invalide.")
        config["sensitivity"] = value
    if "audio_enabled" in data:
        config["audio_enabled"] = bool(data["audio_enabled"])
    if "device" in data:
        try:
            config["device"] = max(0, int(data["device"]))
        except (TypeError, ValueError) as exc:
            raise CameraError("Périphérique invalide.") from exc
    if "clip_seconds" in data:
        try:
            config["clip_seconds"] = max(3, min(60, int(data["clip_seconds"])))
        except (TypeError, ValueError) as exc:
            raise CameraError("Durée de clip invalide.") from exc
    _save_config(config)
    if config["enabled"]:
        start_worker()
    else:
        stop_worker()
    cleanup_expired(config["retention_days"])
    return status()
