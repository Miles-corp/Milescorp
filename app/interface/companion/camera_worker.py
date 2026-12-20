#!/usr/bin/env python3
"""Worker caméra MILES (exécuté dans le venv caméra avec OpenCV + ffmpeg).

Surveillance opt-in : détection de mouvement locale, clips vidéo + audio
conservés sur disque, flux MJPEG live sur 127.0.0.1 uniquement (relayé par le
Companion après authentification). Aucun envoi réseau sortant.
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import cv2
import numpy as np

try:
    import imageio_ffmpeg

    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:  # noqa: BLE001
    FFMPEG = ""

SENSITIVITY_RATIO = {"low": 0.12, "medium": 0.06, "high": 0.03}
DEFAULT_CONFIG = {
    "enabled": False,
    "retention_days": 3,
    "sensitivity": "medium",
    "audio_enabled": True,
    "device": 0,
    "clip_seconds": 10,
    "live_port": 8791,
}

frame_lock = threading.Lock()
latest_jpeg: bytes | None = None
stop_event = threading.Event()


def log(message: str) -> None:
    print(time.strftime("%H:%M:%S"), message, file=sys.stderr, flush=True)


class FrameHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:  # silence
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/health"):
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not self.path.startswith("/stream"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            while not stop_event.is_set():
                with frame_lock:
                    jpeg = latest_jpeg
                if jpeg:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n")
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
                time.sleep(0.12)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return


def start_live_server(port: int) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), FrameHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def load_config(base: Path) -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    try:
        raw = json.loads((base / "config.json").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            config.update(raw)
    except (OSError, ValueError):
        pass
    return config


def write_status(base: Path, payload: dict[str, Any]) -> None:
    temp = base / "status.json.tmp"
    try:
        temp.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, base / "status.json")
    except OSError:
        pass


def cleanup_clips(clips_dir: Path, retention_days: int) -> None:
    cutoff = time.time() - max(1, min(30, int(retention_days))) * 86400
    for meta_path in clips_dir.glob("*.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            started = float(meta.get("started_at") or meta_path.stat().st_mtime)
        except (OSError, ValueError, TypeError):
            started = meta_path.stat().st_mtime
        if started >= cutoff:
            continue
        for suffix in (".json", ".mp4", ".wav", ".tmp"):
            try:
                (clips_dir / (meta_path.stem + suffix)).unlink()
            except OSError:
                pass


class Recorder:
    def __init__(self, clips_dir: Path, config: dict[str, Any]) -> None:
        self.clips_dir = clips_dir
        self.config = config
        self.width = 640
        self.height = 480
        self.fps = 10

    def record(self, frame: np.ndarray, config: dict[str, Any]) -> None:
        clip_id = uuid.uuid4().hex[:16]
        seconds = max(3, min(60, int(config.get("clip_seconds", 10))))
        audio_enabled = bool(config.get("audio_enabled", True))
        started = time.time()
        video_tmp = self.clips_dir / f"{clip_id}.video.tmp.mp4"
        audio_tmp = self.clips_dir / f"{clip_id}.wav"
        final_path = self.clips_dir / f"{clip_id}.mp4"
        meta_path = self.clips_dir / f"{clip_id}.json"
        height, width = frame.shape[:2]
        if not FFMPEG:
            log("ffmpeg indisponible : clip ignoré")
            return
        video_cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", str(self.fps), "-i", "-",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(video_tmp),
        ]
        video_proc = subprocess.Popen(video_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        audio_proc = None
        if audio_enabled:
            try:
                audio_proc = subprocess.Popen(
                    ["arecord", "-q", "-D", "plughw:0", "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", str(seconds), str(audio_tmp)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except OSError:
                audio_proc = None
        try:
            deadline = time.time() + seconds
            frame_interval = 1.0 / self.fps
            while time.time() < deadline and not stop_event.is_set():
                if video_proc.stdin:
                    video_proc.stdin.write(frame.tobytes())
                time.sleep(frame_interval)
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                if video_proc.stdin:
                    video_proc.stdin.close()
            except OSError:
                pass
            video_proc.wait(timeout=20)
            if audio_proc is not None:
                try:
                    audio_proc.wait(timeout=seconds + 10)
                except subprocess.TimeoutExpired:
                    audio_proc.kill()
        if not video_tmp.is_file() or video_tmp.stat().st_size < 100:
            for p in (video_tmp, audio_tmp):
                try:
                    p.unlink()
                except OSError:
                    pass
            log("clip vidéo vide : ignoré")
            return
        has_audio = bool(audio_proc is not None and audio_tmp.is_file() and audio_tmp.stat().st_size > 44)
        if has_audio:
            mux = subprocess.run(
                [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_tmp), "-i", str(audio_tmp),
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-shortest", str(final_path)],
                capture_output=True, timeout=60,
            )
            if mux.returncode != 0 or not final_path.is_file():
                os.replace(video_tmp, final_path)
                has_audio = False
            else:
                try:
                    video_tmp.unlink()
                except OSError:
                    pass
        else:
            os.replace(video_tmp, final_path)
        try:
            audio_tmp.unlink()
        except OSError:
            pass
        meta = {
            "id": clip_id,
            "started_at": started,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "duration": seconds,
            "audio": has_audio,
            "trigger": "motion",
        }
        try:
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
        log(f"clip {clip_id} enregistré ({seconds}s, audio={has_audio})")


def main() -> int:
    global latest_jpeg
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    args = parser.parse_args()
    base = Path(args.dir)
    clips_dir = base / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    def handle_stop(*_a: Any) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)

    config = load_config(base)
    device = int(config.get("device", 0))
    live_port = int(config.get("live_port", 8791))
    try:
        live_server = start_live_server(live_port)
    except OSError as exc:
        log(f"port live indisponible: {exc}")
        live_server = None
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        log(f"caméra {device} introuvable")
        write_status(base, {"running": False, "error": "camera_unavailable"})
        return 1
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 10)
    recorder = Recorder(clips_dir, config)
    previous: np.ndarray | None = None
    recording_until = 0.0
    last_motion = 0.0
    last_status = 0.0
    last_cleanup = 0.0
    log(f"worker démarré (device={device}, live={live_port})")
    try:
        while not stop_event.is_set():
            config = load_config(base)
            if not config.get("enabled", True):
                break
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.2)
                continue
            ok_jpg, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            if ok_jpg:
                with frame_lock:
                    latest_jpeg = encoded.tobytes()
            gray = cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (5, 5), 0)
            now = time.time()
            if previous is not None and now > recording_until:
                diff = cv2.absdiff(previous, gray)
                _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
                ratio = float(np.count_nonzero(thresh)) / float(thresh.size)
                threshold = SENSITIVITY_RATIO.get(str(config.get("sensitivity", "medium")), 0.06)
                if ratio >= threshold:
                    last_motion = now
                    recording_until = now + int(config.get("clip_seconds", 10)) + 2
                    write_status(base, {"running": True, "recording": True, "last_motion_at": now, "live_port": live_port, "device": device})
                    recorder.record(frame, config)
                    previous = None
                    write_status(base, {"running": True, "recording": False, "last_motion_at": last_motion, "live_port": live_port, "device": device})
                    continue
            previous = gray
            if now - last_status > 1.0:
                last_status = now
                write_status(base, {"running": True, "recording": False, "last_motion_at": last_motion or None, "live_port": live_port, "device": device})
            if now - last_cleanup > 300:
                last_cleanup = now
                cleanup_clips(clips_dir, int(config.get("retention_days", 3)))
            time.sleep(0.08)
    finally:
        cap.release()
        if live_server is not None:
            live_server.shutdown()
            live_server.server_close()
        write_status(base, {"running": False})
        log("worker arrêté")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
