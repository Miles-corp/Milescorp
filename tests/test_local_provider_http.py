"""Test d'integration HTTP du fournisseur local (faux serveur Ollama).

Verifie que LocalProvider parle bien /api/tags et /v1/chat/completions et que
MILES peut repondre via le fournisseur local quand le serveur repond.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.ai_providers.local import LocalProvider
from app.config.settings import Settings
from app.interface.web import WebApp


class _FakeOllamaHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        return

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/tags":
            self._json(
                200,
                {
                    "models": [
                        {"name": "nomic-embed-text:latest"},
                        {"name": "qwen2.5:7b"},
                        {"name": "qwen2.5:3b"},
                    ]
                },
            )
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/chat/completions":
            self._json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or "0")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._json(400, {"error": "bad json"})
            return
        if payload.get("model") not in ("qwen2.5:3b", "qwen2.5:7b"):
            self._json(404, {"error": f"model '{payload.get('model')}' not found"})
            return
        self.server.requests.append(payload)  # type: ignore[attr-defined]
        self._json(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Bonjour, je suis MILES en local.",
                        }
                    }
                ]
            },
        )


class LocalProviderHttpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllamaHandler)
        self.server.requests = []  # type: ignore[attr-defined]
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_local_provider_sonde_et_repond(self) -> None:
        provider = LocalProvider(
            base_url="http://127.0.0.1:%d" % self.port,
            model="qwen2.5:3b",
            timeout=5,
        )
        self.assertTrue(provider.is_available())
        reply = provider.chat([{"role": "user", "content": "hello"}])
        self.assertIn("MILES", reply)
        requests = self.server.requests  # type: ignore[attr-defined]
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["model"], "qwen2.5:3b")
        self.assertEqual(requests[0]["messages"][-1]["content"], "hello")

    def test_decouverte_automatique_du_modele_local(self) -> None:
        provider = LocalProvider(
            base_url="http://127.0.0.1:%d" % self.port,
            model="miles-local",
            timeout=5,
        )
        reply = provider.chat([{"role": "user", "content": "hello"}])
        self.assertIn("MILES", reply)
        self.assertEqual(provider.model, "qwen2.5:3b")
        requests = self.server.requests  # type: ignore[attr-defined]
        self.assertEqual(requests[-1]["model"], "qwen2.5:3b")

    def test_modele_absent_redecouvert_et_retente(self) -> None:
        provider = LocalProvider(
            base_url="http://127.0.0.1:%d" % self.port,
            model="ancien-modele:1b",
            timeout=5,
        )
        reply = provider.chat([{"role": "user", "content": "hello"}])
        self.assertIn("MILES", reply)
        self.assertEqual(provider.model, "qwen2.5:3b")
        requests = self.server.requests  # type: ignore[attr-defined]
        self.assertEqual(requests[-1]["model"], "qwen2.5:3b")

    def test_miles_repond_via_local_avec_identite(self) -> None:
        provider = LocalProvider(
            base_url="http://127.0.0.1:%d" % self.port,
            model="qwen2.5:3b",
            timeout=5,
        )
        app = WebApp(settings=Settings(), provider=provider)
        result = app.send_message("hello", provider_name="local", identity=True)
        self.assertIn("response", result, result)
        self.assertIn("MILES", result["response"])
        self.assertEqual(result["provider"], "miles")
        requests = self.server.requests  # type: ignore[attr-defined]
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["messages"][0]["role"], "system")
        self.assertIn("Tu es MILES", requests[0]["messages"][0]["content"])


if __name__ == "__main__":
    unittest.main()
