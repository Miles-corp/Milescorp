"""Tests de la frontiere de confiance : pas d'historique brut envoye au cloud."""

from __future__ import annotations

import unittest

from app.ai_providers.local import LocalProvider
from app.config.settings import Settings
from app.interface.web import WebApp


class _RecordingProvider:
    name = "fake-cloud"

    def __init__(self, reply: str = "ok") -> None:
        self.reply = reply
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages: list[dict[str, str]]) -> str:
        self.calls.append([dict(item) for item in messages])
        return self.reply


class CloudContextBoundaryTest(unittest.TestCase):
    def test_cloud_ne_recoit_que_le_message_courant(self) -> None:
        provider = _RecordingProvider()
        app = WebApp(settings=Settings(), provider=provider)
        app.send_message("Mon code secret est 1234", identity=True)
        app.send_message("Quelle heure est-il ?", identity=True)
        self.assertEqual(len(provider.calls), 2)
        messages = provider.calls[1]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertIn("Tu es MILES", messages[0]["content"])
        self.assertEqual(messages[-1]["content"], "Quelle heure est-il ?")
        dumped = " ".join(str(m.get("content", "")) for m in messages)
        self.assertNotIn("1234", dumped)
        self.assertNotIn("Mon code secret", dumped)
        # Le premier appel ne contient evidemment pas encore l'historique.
        self.assertEqual([m["role"] for m in provider.calls[0]], ["system", "user"])

    def test_local_conserve_l_historique(self) -> None:
        provider = LocalProvider(base_url="http://127.0.0.1:1", model="qwen2.5:3b", timeout=1)
        calls: list[list[dict[str, str]]] = []

        def fake_chat(messages: list[dict[str, str]]) -> str:
            calls.append([dict(item) for item in messages])
            return "ok"

        provider.chat = fake_chat  # type: ignore[assignment]
        app = WebApp(settings=Settings(), provider=provider)
        app.send_message("Premier message local", identity=True)
        app.send_message("Deuxieme message local", identity=True)
        self.assertEqual(len(calls), 2)
        contents = [m["content"] for m in calls[1]]
        self.assertTrue(any("Premier message local" in c for c in contents))
        self.assertTrue(any("Deuxieme message local" in c for c in contents))
        self.assertEqual(calls[1][0]["role"], "system")


if __name__ == "__main__":
    unittest.main()
