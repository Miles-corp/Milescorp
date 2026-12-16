"""En-têtes HTTP des fournisseurs : User-Agent et clé Gemini hors URL."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from app.ai_providers.gemini import GeminiProvider
from app.ai_providers.remote import MILES_USER_AGENT, RemoteProvider

CLE = "sk-test-secret-ne-doit-pas-fuir"


class _Resp:
    def __init__(self, status: int, body: bytes = b"{}") -> None:
        self.status = status
        self._body = body

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


class TestHeadersFournisseurs(unittest.TestCase):
    def test_user_agent_explicite_sur_le_chat_et_la_sonde(self) -> None:
        provider = RemoteProvider(
            base_url="https://api.groq.com/openai/v1",
            model="openai/gpt-oss-120b",
            api_key=CLE,
        )
        corps = json.dumps(
            {"choices": [{"message": {"content": "ok"}}]}
        ).encode("utf-8")

        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(200, corps),
        ) as chat:
            self.assertEqual(
                provider.chat([{"role": "user", "content": "bonjour"}]),
                "ok",
            )
        requete_chat = chat.call_args[0][0]
        self.assertEqual(requete_chat.get_header("User-agent"), MILES_USER_AGENT)
        self.assertNotIn(CLE, requete_chat.full_url)

        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(200),
        ) as probe:
            self.assertTrue(provider.is_available())
        requete_probe = probe.call_args[0][0]
        self.assertEqual(requete_probe.get_header("User-agent"), MILES_USER_AGENT)

    def test_gemini_cle_en_entete_jamais_dans_url(self) -> None:
        provider = GeminiProvider(api_key=CLE, model="gemini-test")
        corps = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        ).encode("utf-8")
        with patch(
            "app.ai_providers.gemini.urllib.request.urlopen",
            return_value=_Resp(200, corps),
        ) as m:
            self.assertEqual(
                provider.chat([{"role": "user", "content": "bonjour"}]),
                "ok",
            )
        requete = m.call_args[0][0]
        self.assertNotIn(CLE, requete.full_url)
        self.assertNotIn("key=", requete.full_url)
        self.assertEqual(requete.get_header("X-goog-api-key"), CLE)

        with patch(
            "app.ai_providers.gemini.urllib.request.urlopen",
            return_value=_Resp(200),
        ) as probe:
            self.assertTrue(provider.is_available())
        requete_probe = probe.call_args[0][0]
        self.assertNotIn(CLE, requete_probe.full_url)
        self.assertEqual(requete_probe.get_header("X-goog-api-key"), CLE)


if __name__ == "__main__":
    unittest.main()
