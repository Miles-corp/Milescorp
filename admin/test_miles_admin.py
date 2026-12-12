import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from admin import miles_admin as m


class TotpTests(unittest.TestCase):
    def test_rfc_vector(self) -> None:
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(m.totp_code(secret, 59, digits=8), "94287082")

    def test_verify_window(self) -> None:
        secret = m.new_totp_secret()
        code = m.totp_code(secret)
        self.assertTrue(m.verify_totp(secret, code))
        self.assertFalse(m.verify_totp(secret, "000000"))


class PasswordTests(unittest.TestCase):
    def test_hash_verify(self) -> None:
        salt, digest = m.hash_password("un-mot-de-passe-solide")
        self.assertTrue(m.verify_password("un-mot-de-passe-solide", salt, digest))
        self.assertFalse(m.verify_password("autre", salt, digest))


class MarkerTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        body = m.make_body(
            "notes",
            {"mode": "iso", "version": "1.1.4", "sha256": "abc", "uploader": "a@b"},
        )
        parsed = m.parse_marker(body)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["version"], "1.1.4")

    def test_absent(self) -> None:
        self.assertIsNone(m.parse_marker("aucun marqueur"))

    def test_notes_cannot_break_marker(self) -> None:
        body = m.make_body("x --> y", {"mode": "app", "version": "1.1.5"})
        self.assertIsNotNone(m.parse_marker(body))


class TagTests(unittest.TestCase):
    def test_tag_format(self) -> None:
        tag = m.release_tag("iso", "1.2.3")
        self.assertRegex(tag, r"^miles-iso-1\.2\.3-\d{14}$")


@unittest.skipUnless(os.name == "nt", "DPAPI Windows uniquement")
class DpapiTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        secret = m.new_totp_secret()
        wrapped = m.protect(secret.encode("ascii"))
        self.assertNotIn(secret, wrapped)
        self.assertEqual(m.unprotect(wrapped).decode("ascii"), secret)


if __name__ == "__main__":
    unittest.main()
