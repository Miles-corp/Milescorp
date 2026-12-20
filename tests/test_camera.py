"""Tests du module caméra (configuration, clips, rétention) sans matériel."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import camera


class CameraTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.dict(os.environ, {"MILES_CAMERA_DIR": self._tmp.name})
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        (self.base / "clips").mkdir(parents=True, exist_ok=True)

    def _make_clip(self, clip_id: str, started_at: float, age_days: float = 0) -> None:
        clips = self.base / "clips"
        (clips / f"{clip_id}.mp4").write_bytes(b"\x00" * 200)
        (clips / f"{clip_id}.json").write_text(
            json.dumps(
                {
                    "id": clip_id,
                    "started_at": started_at,
                    "created_at": "2026-12-20T10:00:00",
                    "duration": 10,
                    "audio": True,
                    "trigger": "motion",
                }
            ),
            encoding="utf-8",
        )

    def test_config_par_defaut_desactivee(self) -> None:
        config = camera.load_config()
        self.assertFalse(config["enabled"])
        self.assertEqual(config["retention_days"], 3)
        self.assertTrue(config["audio_enabled"])
        self.assertEqual(config["sensitivity"], "medium")

    def test_mise_a_jour_parametres_valides(self) -> None:
        with mock.patch.object(camera, "start_worker", return_value=True) as start:
            status = camera.update_settings(
                {"enabled": True, "retention_days": 5, "sensitivity": "high", "audio_enabled": False}
            )
        self.assertTrue(start.called)
        self.assertTrue(status["enabled"])
        self.assertEqual(status["retention_days"], 5)
        self.assertEqual(status["sensitivity"], "high")
        self.assertFalse(status["audio_enabled"])
        with self.assertRaises(camera.CameraError):
            camera.update_settings({"retention_days": 99})
        with self.assertRaises(camera.CameraError):
            camera.update_settings({"sensitivity": "extreme"})
        with mock.patch.object(camera, "stop_worker", return_value=True) as stop:
            status = camera.update_settings({"enabled": False})
        self.assertTrue(stop.called)
        self.assertFalse(status["enabled"])

    def test_liste_et_suppression_des_clips(self) -> None:
        now = time.time()
        self._make_clip("a1b2c3d4", now - 60)
        self._make_clip("e5f60708", now - 120)
        clips = camera.list_clips()
        self.assertEqual(len(clips), 2)
        self.assertEqual(clips[0]["id"], "a1b2c3d4")
        self.assertTrue(clips[0]["audio"])
        found = camera.get_clip("a1b2c3d4")
        self.assertIsNotNone(found)
        self.assertTrue(found[0].name.endswith(".mp4"))
        self.assertIsNone(camera.get_clip("../secret"))
        self.assertTrue(camera.delete_clip("a1b2c3d4"))
        self.assertEqual(len(camera.list_clips()), 1)

    def test_retention_supprime_les_clips_perimes(self) -> None:
        now = time.time()
        self._make_clip("aaaaaaaa", now - 4 * 86400)
        self._make_clip("bbbbbbbb", now - 3600)
        removed = camera.cleanup_expired(3)
        self.assertEqual(removed, 1)
        ids = [clip["id"] for clip in camera.list_clips()]
        self.assertEqual(ids, ["bbbbbbbb"])

    def test_status_sans_worker(self) -> None:
        status = camera.status()
        self.assertFalse(status["enabled"])
        self.assertFalse(status["running"])
        self.assertIn("opt-in", status["privacy"])


if __name__ == "__main__":
    unittest.main()
