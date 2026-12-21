"""Tests du socle Porte + trois cockpits (prototype, aucun secret réel)."""

from __future__ import annotations

import unittest

from app.security import cockpits as sec


class FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


K1 = b"test-key-c1-0123456789abcdef"
K2 = b"test-key-c2-0123456789abcdef"
K3 = b"test-key-c3-0123456789abcdef"
ANTIBOT_KEY = b"test-key-antibot-0123456789"


def build_stack(clock: FakeClock, *, difficulty_bits: int = 4, rate_limit: int = 10,
                max_failures: int = 5, lock_seconds: float = 300.0):
    audit = sec.AuditChain(clock=clock)
    firewall = sec.AntiBotFirewall(
        ANTIBOT_KEY,
        difficulty_bits=difficulty_bits,
        rate_limit=rate_limit,
        challenge_ttl=60.0,
        clock=clock,
    )
    issuer_t1 = sec.TicketIssuer(K1, issuer="c1", audience="c2", stage="c1", ttl=30.0, clock=clock)
    verifier_t1 = sec.TicketVerifier(K1, issuer="c1", audience="c2", stage="c1", clock=clock)
    issuer_t2 = sec.TicketIssuer(K2, issuer="c2", audience="c3", stage="c2", ttl=30.0, clock=clock)
    verifier_t2 = sec.TicketVerifier(K2, issuer="c2", audience="c3", stage="c2", clock=clock)
    issuer_cap = sec.TicketIssuer(K3, issuer="c3", audience="service", stage="cap", ttl=15.0, clock=clock)
    verifier_cap = sec.TicketVerifier(K3, issuer="c3", audience="service", stage="cap", clock=clock)

    c1 = sec.Cockpit1(firewall, issuer_t1, audit=audit)
    gate = sec.GateSas(firewall, c1)
    admin_secret = sec.generate_admin_secret()
    c2 = sec.Cockpit2(
        verifier_t1,
        issuer_t2,
        sec.hash_admin_secret(admin_secret),
        allowed_scopes={"sensors:read", "chat:write"},
        max_failures=max_failures,
        lock_seconds=lock_seconds,
        clock=clock,
        audit=audit,
    )
    rules = [
        sec.PolicyRule("sensors:read", "sensors/*", "read", "alice"),
        sec.PolicyRule("chat:write", "chat/messages", "write", "alice"),
    ]
    c3 = sec.Cockpit3(verifier_t2, issuer_cap, rules, audit=audit)
    gate_service = sec.CapabilityGate(
        verifier_cap,
        {("sensors/temperature", "read"): lambda: {"value": 21.5, "unit": "C"}},
    )
    return {
        "clock": clock,
        "audit": audit,
        "firewall": firewall,
        "gate": gate,
        "c1": c1,
        "c2": c2,
        "c3": c3,
        "admin_secret": admin_secret,
        "service": gate_service,
    }


class SecretAdminTests(unittest.TestCase):
    def test_secret_aleatoire_unique_et_suffisamment_long(self) -> None:
        a = sec.generate_admin_secret()
        b = sec.generate_admin_secret()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 43)
        with self.assertRaises(ValueError):
            sec.generate_admin_secret(16)

    def test_hash_et_verification_sans_stockage_en_clair(self) -> None:
        secret = sec.generate_admin_secret()
        stored = sec.hash_admin_secret(secret)
        self.assertNotIn(secret, stored)
        self.assertTrue(stored.startswith("scrypt$"))
        self.assertTrue(sec.verify_admin_secret(secret, stored))
        self.assertFalse(sec.verify_admin_secret(secret + "x", stored))
        self.assertFalse(sec.verify_admin_secret(secret, "invalide"))
        # Deux dérivations du même secret produisent des empreintes différentes (sel aléatoire).
        self.assertNotEqual(stored, sec.hash_admin_secret(secret))


class AntiBotTests(unittest.TestCase):
    def test_preuve_de_travail_valide_puis_rejeu_refuse(self) -> None:
        clock = FakeClock()
        firewall = sec.AntiBotFirewall(ANTIBOT_KEY, difficulty_bits=6, clock=clock)
        challenge = firewall.issue_challenge("client-1")
        nonce = firewall.solve(challenge)
        firewall.verify_proof(challenge, nonce, "client-1")
        with self.assertRaises(sec.SecurityError):
            firewall.verify_proof(challenge, nonce, "client-1")

    def test_mauvais_client_mauvaise_preuve_et_expiration(self) -> None:
        clock = FakeClock()
        firewall = sec.AntiBotFirewall(ANTIBOT_KEY, difficulty_bits=6, challenge_ttl=10.0, clock=clock)
        challenge = firewall.issue_challenge("client-1")
        nonce = firewall.solve(challenge)
        with self.assertRaises(sec.SecurityError):
            firewall.verify_proof(challenge, nonce, "client-2")
        with self.assertRaises(sec.SecurityError):
            firewall.verify_proof(challenge, "0", "client-1")
        clock.advance(11.0)
        with self.assertRaises(sec.SecurityError):
            firewall.verify_proof(challenge, nonce, "client-1")
        with self.assertRaises(sec.SecurityError):
            firewall.verify_proof("degrade.signature", nonce, "client-1")

    def test_limitation_de_debit(self) -> None:
        clock = FakeClock()
        firewall = sec.AntiBotFirewall(
            ANTIBOT_KEY, difficulty_bits=4, rate_limit=2, rate_window=30.0, clock=clock
        )
        firewall.check_rate("client-1")
        firewall.check_rate("client-1")
        with self.assertRaises(sec.SecurityError):
            firewall.check_rate("client-1")
        clock.advance(31.0)
        firewall.check_rate("client-1")


class TicketTests(unittest.TestCase):
    def test_ticket_signe_borné_et_a_usage_unique(self) -> None:
        clock = FakeClock()
        issuer = sec.TicketIssuer(K1, issuer="c1", audience="c2", stage="c1", ttl=30.0, clock=clock)
        verifier = sec.TicketVerifier(K1, issuer="c1", audience="c2", stage="c1", clock=clock)
        token = issuer.issue("alice", ["sensors:read"])
        claims = verifier.verify(token, required_scope=("sensors:read",))
        self.assertEqual(claims.sub, "alice")
        with self.assertRaises(sec.SecurityError):
            verifier.verify(token)  # rejeu
        token2 = issuer.issue("alice")
        with self.assertRaises(sec.SecurityError):
            verifier.verify(token2, required_scope=("admin:all",))
        token3 = issuer.issue("alice")
        with self.assertRaises(sec.SecurityError):
            sec.TicketVerifier(K1, issuer="c1", audience="c3", stage="c1", clock=clock).verify(token3)
        token4 = issuer.issue("alice")
        clock.advance(31.0)
        with self.assertRaises(sec.SecurityError):
            verifier.verify(token4)

    def test_signature_forgee_et_mauvaise_cle_refusees(self) -> None:
        clock = FakeClock()
        issuer = sec.TicketIssuer(K1, issuer="c1", audience="c2", stage="c1", clock=clock)
        token = issuer.issue("alice")
        body, _sig = token.split(".", 1)
        with self.assertRaises(sec.SecurityError):
            sec.TicketVerifier(K1, issuer="c1", audience="c2", stage="c1", clock=clock).verify(
                body + ".AAAA"
            )
        with self.assertRaises(sec.SecurityError):
            sec.TicketVerifier(K2, issuer="c1", audience="c2", stage="c1", clock=clock).verify(token)


class FlowTests(unittest.TestCase):
    def _enter(self, stack, client_id: str = "alice") -> str:
        gate = stack["gate"]
        challenge = gate.challenge(client_id)
        nonce = stack["firewall"].solve(challenge)
        return gate.submit(client_id, challenge, nonce)

    def test_flux_complet_et_circulation_donnees_par_c3(self) -> None:
        stack = build_stack(FakeClock())
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        cap = stack["c3"].authorize(t2, "sensors/temperature", "read")
        data = stack["service"].execute(cap, "sensors/temperature", "read")
        self.assertEqual(data, {"value": 21.5, "unit": "C"})
        # Capacité à usage unique.
        with self.assertRaises(sec.SecurityError):
            stack["service"].execute(cap, "sensors/temperature", "read")
        self.assertTrue(stack["audit"].verify())

    def test_saut_et_retour_d_etape_refuses(self) -> None:
        stack = build_stack(FakeClock())
        t1 = self._enter(stack)
        # T1 ne peut pas ouvrir C3 directement.
        with self.assertRaises(sec.SecurityError):
            stack["c3"].authorize(t1, "sensors/temperature", "read")
        # T2 ne peut pas être présenté à C2 ni à C1.
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        with self.assertRaises(sec.SecurityError):
            stack["c2"].authorize(t2, stack["admin_secret"], ["sensors:read"])
        # La porte n'expose ni C2, ni C3, ni le secret admin.
        self.assertFalse(hasattr(stack["gate"], "admin_secret"))
        self.assertNotIn(stack["admin_secret"], repr(stack["gate"].__dict__))

    def test_mauvais_secret_admin_verrouillage_et_audit(self) -> None:
        clock = FakeClock()
        stack = build_stack(clock, max_failures=3, lock_seconds=60.0)
        for _ in range(3):
            t1 = self._enter(stack)
            with self.assertRaises(sec.SecurityError):
                stack["c2"].authorize(t1, "mauvais-secret", ["sensors:read"])
        # Même avec un ticket valide et le bon secret, le cockpit est verrouillé.
        t1 = self._enter(stack)
        with self.assertRaises(sec.SecurityError):
            stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        clock.advance(61.0)
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        self.assertTrue(t2)
        self.assertTrue(stack["audit"].verify())
        denials = [e for e in stack["audit"].entries if e["event"].get("decision") == "deny"]
        self.assertGreaterEqual(len(denials), 3)
        self.assertNotIn("mauvais-secret", repr(stack["audit"].entries))

    def test_portee_refusee_et_politique_deny_by_default(self) -> None:
        stack = build_stack(FakeClock())
        t1 = self._enter(stack)
        with self.assertRaises(sec.SecurityError):
            stack["c2"].authorize(t1, stack["admin_secret"], ["admin:all"])
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        with self.assertRaises(sec.SecurityError):
            stack["c3"].authorize(t2, "secrets/env", "read")
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        with self.assertRaises(sec.SecurityError):
            stack["c3"].authorize(t2, "sensors/temperature", "write")
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        with self.assertRaises(sec.SecurityError):
            stack["c3"].authorize(t2, "actuators/led", "read")  # aucune règle

    def test_ticket_expire_refuse_avant_c3(self) -> None:
        clock = FakeClock()
        stack = build_stack(clock)
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        clock.advance(31.0)
        with self.assertRaises(sec.SecurityError):
            stack["c3"].authorize(t2, "sensors/temperature", "read")

    def test_chaine_audit_detecte_une_alteration(self) -> None:
        stack = build_stack(FakeClock())
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        cap = stack["c3"].authorize(t2, "sensors/temperature", "read")
        stack["service"].execute(cap, "sensors/temperature", "read")
        self.assertTrue(stack["audit"].verify())
        entries = stack["audit"]._entries  # test d'altération volontaire
        entries[1]["event"]["decision"] = "deny"
        self.assertFalse(stack["audit"].verify())

    def test_aucun_secret_dans_le_journal_d_audit(self) -> None:
        stack = build_stack(FakeClock())
        t1 = self._enter(stack)
        t2 = stack["c2"].authorize(t1, stack["admin_secret"], ["sensors:read"])
        cap = stack["c3"].authorize(t2, "sensors/temperature", "read")
        stack["service"].execute(cap, "sensors/temperature", "read")
        rendered = repr(stack["audit"].entries)
        self.assertNotIn(stack["admin_secret"], rendered)
        for key in (K1, K2, K3, ANTIBOT_KEY):
            self.assertNotIn(key.decode("ascii"), rendered)


if __name__ == "__main__":
    unittest.main()
