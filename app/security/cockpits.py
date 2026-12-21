"""Porte unique et trois cockpits de validation MILES — socle de référence.

Ce module est un prototype **non déployé** : il formalise les invariants de
sécurité décrits dans ``docs/specs/SECURITY_COCKPITS_V1.md`` (DEC-073) avec
la bibliothèque standard uniquement.

Flux strictement progressif :

    Porte (SAS) -> Cockpit 1 (identification / anti-bot) -> T1
                -> Cockpit 2 (admin + secret aléatoire)  -> T2
                -> Cockpit 3 (droits / données)          -> CAP
                -> service interne (vérifie CAP)

Principes :
- la porte ne détient aucune clé de cockpit ni secret admin ;
- chaque cockpit a sa propre clé (K1, K2, K3) et ne peut pas fabriquer les
  tickets d'un autre étage ;
- chaque ticket est signé, daté, borné à une audience et à une étape, à usage
  unique (anti-rejeu) et de courte durée ;
- C3 applique une politique « tout refuser par défaut » ;
- les décisions sont journalisées dans une chaîne d'audit infalsifiable.

Limite assumée du prototype : signatures HMAC symétriques (le vérificateur
détient la clé de l'émetteur). La cible de production utilisera des signatures
asymétriques (Ed25519) ou des sockets Unix avec contrôle de pair, sans changer
les interfaces de ce module.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence


class SecurityError(Exception):
    """Refus de sécurité générique, message sûr et sans secret."""


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _canonical_json(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


# ---------------------------------------------------------------------------
# Secret administrateur aléatoire
# ---------------------------------------------------------------------------


def generate_admin_secret(nbytes: int = 32) -> str:
    """Génère un secret administrateur aléatoire (>= 256 bits par défaut)."""
    if nbytes < 32:
        raise ValueError("Le secret administrateur doit contenir au moins 256 bits.")
    return secrets.token_urlsafe(nbytes)


def hash_admin_secret(
    secret: str,
    *,
    salt: Optional[bytes] = None,
    n: int = 2**14,
    r: int = 8,
    p: int = 1,
) -> str:
    """Dérive le secret avec scrypt et retourne une chaîne auto-décrite."""
    if not secret or len(secret) < 32:
        raise ValueError("Secret administrateur trop court.")
    salt = salt or secrets.token_bytes(16)
    if len(salt) < 16:
        raise ValueError("Sel trop court.")
    derived = hashlib.scrypt(
        secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024
    )
    return f"scrypt${n}${r}${p}${_b64e(salt)}${_b64e(derived)}"


def verify_admin_secret(secret: str, stored: str) -> bool:
    """Vérifie un secret administrateur en temps constant."""
    try:
        scheme, n_s, r_s, p_s, salt_s, hash_s = stored.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = _b64d(salt_s)
        expected = _b64d(hash_s)
        derived = hashlib.scrypt(
            secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected),
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Pare-feu anti-bot : limitation de débit + preuve de travail à usage unique
# ---------------------------------------------------------------------------


class AntiBotFirewall:
    """Défis de preuve de travail locaux, à usage unique, et limitation de débit."""

    def __init__(
        self,
        key: bytes,
        *,
        challenge_ttl: float = 60.0,
        difficulty_bits: int = 12,
        rate_limit: int = 10,
        rate_window: float = 60.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if len(key) < 16:
            raise ValueError("Clé anti-bot trop courte.")
        if difficulty_bits < 1 or difficulty_bits > 28:
            raise ValueError("Difficulté de preuve de travail invalide.")
        self._key = key
        self._ttl = challenge_ttl
        self._bits = difficulty_bits
        self._rate_limit = rate_limit
        self._rate_window = rate_window
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._used: dict[str, float] = {}

    def _sign(self, body: str) -> str:
        return _b64e(hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest())

    def _prune(self, now: float) -> None:
        for cid in list(self._used):
            if self._used[cid] <= now:
                del self._used[cid]

    def check_rate(self, client_id: str) -> None:
        """Refuse si le client dépasse son quota de requêtes."""
        now = self._clock()
        hits = self._hits[client_id]
        while hits and hits[0] <= now - self._rate_window:
            hits.popleft()
        if len(hits) >= self._rate_limit:
            raise SecurityError("Trop de requêtes : réessayez plus tard.")
        hits.append(now)

    def issue_challenge(self, client_id: str) -> str:
        """Émet un défi signé lié au client et à une échéance courte."""
        self.check_rate(client_id)
        now = self._clock()
        payload = {
            "cid": secrets.token_urlsafe(12),
            "sub": client_id,
            "iat": now,
            "exp": now + self._ttl,
            "bits": self._bits,
        }
        body = _b64e(_canonical_json(payload))
        return f"{body}.{self._sign(body)}"

    @staticmethod
    def _leading_zero_bits(digest: bytes) -> int:
        bits = 0
        for byte in digest:
            if byte == 0:
                bits += 8
                continue
            bits += 8 - byte.bit_length()
            break
        return bits

    @classmethod
    def solve(cls, challenge: str, *, max_iterations: int = 2_000_000) -> str:
        """Côté client : trouve un nonce satisfaisant la difficulté du défi."""
        body, _sig = challenge.split(".", 1)
        payload = json.loads(_b64d(body))
        bits = int(payload["bits"])
        for nonce in range(max_iterations):
            digest = hashlib.sha256(f"{challenge}:{nonce}".encode("ascii")).digest()
            if cls._leading_zero_bits(digest) >= bits:
                return str(nonce)
        raise SecurityError("Défi anti-bot non résolu.")

    def verify_proof(self, challenge: str, nonce: str, client_id: str) -> None:
        """Vérifie signature, échéance, client, difficulté et non-rejeu."""
        now = self._clock()
        self._prune(now)
        try:
            body, sig = challenge.split(".", 1)
            expected = self._sign(body)
            if not hmac.compare_digest(sig, expected):
                raise SecurityError("Défi anti-bot invalide.")
            payload = json.loads(_b64d(body))
            cid = str(payload["cid"])
            if payload.get("sub") != client_id:
                raise SecurityError("Défi anti-bot lié à un autre client.")
            if float(payload["exp"]) <= now:
                raise SecurityError("Défi anti-bot expiré.")
            if cid in self._used:
                raise SecurityError("Défi anti-bot déjà utilisé.")
            bits = int(payload["bits"])
            digest = hashlib.sha256(f"{challenge}:{nonce}".encode("ascii")).digest()
            if self._leading_zero_bits(digest) < bits:
                raise SecurityError("Preuve de travail insuffisante.")
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise SecurityError("Défi anti-bot illisible.") from exc
        self._used[cid] = float(payload["exp"])


# ---------------------------------------------------------------------------
# Tickets signés par étage (T1, T2, CAP)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Claims:
    iss: str
    aud: str
    sub: str
    scope: tuple[str, ...]
    iat: float
    exp: float
    jti: str
    stage: str
    extra: Mapping[str, Any]


class TicketIssuer:
    """Émet des tickets signés, bornés à une audience et à une étape."""

    def __init__(
        self,
        key: bytes,
        *,
        issuer: str,
        audience: str,
        stage: str,
        ttl: float = 30.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if len(key) < 16:
            raise ValueError("Clé de ticket trop courte.")
        self._key = key
        self.issuer = issuer
        self.audience = audience
        self.stage = stage
        self.ttl = ttl
        self._clock = clock

    def _sign(self, body: str) -> str:
        return _b64e(hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest())

    def issue(
        self,
        subject: str,
        scope: Iterable[str] = (),
        *,
        extra: Optional[Mapping[str, Any]] = None,
        ttl: Optional[float] = None,
    ) -> str:
        now = self._clock()
        lifetime = self.ttl if ttl is None else min(float(ttl), self.ttl)
        payload = {
            "iss": self.issuer,
            "aud": self.audience,
            "sub": subject,
            "scope": sorted({str(item) for item in scope}),
            "iat": now,
            "exp": now + lifetime,
            "jti": secrets.token_urlsafe(16),
            "stage": self.stage,
            "extra": dict(extra or {}),
        }
        body = _b64e(_canonical_json(payload))
        return f"{body}.{self._sign(body)}"


class TicketVerifier:
    """Vérifie les tickets d'un émetteur donné et bloque tout rejeu."""

    def __init__(
        self,
        key: bytes,
        *,
        issuer: str,
        audience: str,
        stage: str,
        clock: Callable[[], float] = time.time,
        max_ttl: float = 120.0,
    ) -> None:
        self._key = key
        self.issuer = issuer
        self.audience = audience
        self.stage = stage
        self._clock = clock
        self._max_ttl = max_ttl
        self._used: dict[str, float] = {}

    def _sign(self, body: str) -> str:
        return _b64e(hmac.new(self._key, body.encode("ascii"), hashlib.sha256).digest())

    def _prune(self, now: float) -> None:
        for jti in list(self._used):
            if self._used[jti] <= now:
                del self._used[jti]

    def verify(
        self,
        token: str,
        *,
        required_scope: Sequence[str] = (),
        consume: bool = True,
    ) -> Claims:
        now = self._clock()
        self._prune(now)
        try:
            body, sig = token.split(".", 1)
            if not hmac.compare_digest(sig, self._sign(body)):
                raise SecurityError("Ticket invalide.")
            payload = json.loads(_b64d(body))
            if payload["iss"] != self.issuer or payload["aud"] != self.audience:
                raise SecurityError("Ticket hors périmètre.")
            if payload["stage"] != self.stage:
                raise SecurityError("Étape de ticket invalide.")
            iat = float(payload["iat"])
            exp = float(payload["exp"])
            if exp <= now:
                raise SecurityError("Ticket expiré.")
            if iat > now + 5.0 or exp - iat > self._max_ttl:
                raise SecurityError("Durée de ticket invalide.")
            jti = str(payload["jti"])
            if jti in self._used:
                raise SecurityError("Ticket déjà utilisé.")
            scope = tuple(payload.get("scope", ()))
            missing = set(required_scope) - set(scope)
            if missing:
                raise SecurityError("Portée insuffisante.")
            claims = Claims(
                iss=str(payload["iss"]),
                aud=str(payload["aud"]),
                sub=str(payload["sub"]),
                scope=scope,
                iat=iat,
                exp=exp,
                jti=jti,
                stage=str(payload["stage"]),
                extra=dict(payload.get("extra", {})),
            )
        except SecurityError:
            raise
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise SecurityError("Ticket illisible.") from exc
        if consume:
            self._used[claims.jti] = claims.exp
        return claims


# ---------------------------------------------------------------------------
# Chaîne d'audit infalsifiable
# ---------------------------------------------------------------------------


class AuditChain:
    """Journal append-only à hash chaîné, sans secret ni donnée sensible."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._entries: list[dict[str, Any]] = []

    @staticmethod
    def _digest(entry: Mapping[str, Any]) -> str:
        return hashlib.sha256(_canonical_json(entry)).hexdigest()

    def append(self, event: Mapping[str, Any]) -> dict[str, Any]:
        previous = self._entries[-1]["hash"] if self._entries else "0" * 64
        body = {"ts": self._clock(), "prev": previous, "event": dict(event)}
        entry = {**body, "hash": self._digest(body)}
        self._entries.append(entry)
        return dict(entry)

    @property
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(item) for item in self._entries)

    def verify(self) -> bool:
        previous = "0" * 64
        for entry in self._entries:
            body = {"ts": entry["ts"], "prev": previous, "event": entry["event"]}
            if entry["prev"] != previous or entry["hash"] != self._digest(body):
                return False
            previous = entry["hash"]
        return True


# ---------------------------------------------------------------------------
# Les trois cockpits
# ---------------------------------------------------------------------------


class Cockpit1:
    """C1 — identification et anti-bot ; émet T1 (audience C2)."""

    def __init__(
        self,
        firewall: AntiBotFirewall,
        issuer_t1: TicketIssuer,
        *,
        audit: Optional[AuditChain] = None,
    ) -> None:
        if issuer_t1.stage != "c1" or issuer_t1.audience != "c2":
            raise ValueError("C1 doit émettre des tickets d'étape c1 vers c2.")
        self._firewall = firewall
        self._issuer = issuer_t1
        self._audit = audit

    def identify(self, client_id: str, challenge: str, nonce: str) -> str:
        try:
            self._firewall.check_rate(client_id)
            self._firewall.verify_proof(challenge, nonce, client_id)
        except SecurityError:
            if self._audit:
                self._audit.append({"cockpit": "c1", "decision": "deny", "sub": client_id})
            raise
        ticket = self._issuer.issue(client_id)
        if self._audit:
            self._audit.append({"cockpit": "c1", "decision": "grant", "sub": client_id})
        return ticket


class Cockpit2:
    """C2 — contrôle administrateur : T1 + secret aléatoire + portée ; émet T2."""

    def __init__(
        self,
        verifier_t1: TicketVerifier,
        issuer_t2: TicketIssuer,
        admin_secret_hash: str,
        *,
        allowed_scopes: Iterable[str],
        max_failures: int = 5,
        lock_seconds: float = 300.0,
        clock: Callable[[], float] = time.time,
        audit: Optional[AuditChain] = None,
    ) -> None:
        if verifier_t1.stage != "c1" or verifier_t1.audience != "c2":
            raise ValueError("C2 doit vérifier des tickets c1 vers c2.")
        if issuer_t2.stage != "c2" or issuer_t2.audience != "c3":
            raise ValueError("C2 doit émettre des tickets c2 vers c3.")
        self._verifier = verifier_t1
        self._issuer = issuer_t2
        self._secret_hash = admin_secret_hash
        self._allowed = frozenset(allowed_scopes)
        self._max_failures = max_failures
        self._lock_seconds = lock_seconds
        self._clock = clock
        self._failures = 0
        self._locked_until = 0.0
        self._audit = audit

    def _deny(self, subject: str, reason: str) -> None:
        if self._audit:
            self._audit.append(
                {"cockpit": "c2", "decision": "deny", "sub": subject, "reason": reason}
            )

    def authorize(self, ticket1: str, admin_secret: str, scopes: Iterable[str]) -> str:
        now = self._clock()
        if now < self._locked_until:
            self._deny("unknown", "locked")
            raise SecurityError("Contrôle administrateur temporairement verrouillé.")
        try:
            claims = self._verifier.verify(ticket1)
        except SecurityError as exc:
            self._deny("unknown", "bad_ticket")
            raise exc
        if not verify_admin_secret(admin_secret, self._secret_hash):
            self._failures += 1
            if self._failures >= self._max_failures:
                self._locked_until = now + self._lock_seconds
                self._failures = 0
            self._deny(claims.sub, "bad_secret")
            raise SecurityError("Secret administrateur invalide.")
        self._failures = 0
        requested = frozenset(str(scope) for scope in scopes)
        if not requested or not requested <= self._allowed:
            self._deny(claims.sub, "scope_refused")
            raise SecurityError("Portée demandée refusée.")
        ticket2 = self._issuer.issue(claims.sub, sorted(requested))
        if self._audit:
            self._audit.append(
                {
                    "cockpit": "c2",
                    "decision": "grant",
                    "sub": claims.sub,
                    "scopes": sorted(requested),
                }
            )
        return ticket2


@dataclass(frozen=True)
class PolicyRule:
    scope: str
    resource: str
    action: str
    audience: str


class Cockpit3:
    """C3 — politique deny-by-default ; T2 -> capacité CAP signée (K3)."""

    def __init__(
        self,
        verifier_t2: TicketVerifier,
        issuer_cap: TicketIssuer,
        rules: Iterable[PolicyRule],
        *,
        audit: Optional[AuditChain] = None,
    ) -> None:
        if verifier_t2.stage != "c2" or verifier_t2.audience != "c3":
            raise ValueError("C3 doit vérifier des tickets c2 vers c3.")
        if issuer_cap.stage != "cap":
            raise ValueError("C3 doit émettre des capacités d'étape cap.")
        self._verifier = verifier_t2
        self._issuer = issuer_cap
        self._rules = tuple(rules)
        self._audit = audit

    @staticmethod
    def _matches(pattern: str, resource: str) -> bool:
        return pattern == resource or (pattern.endswith("*") and resource.startswith(pattern[:-1]))

    def _deny(self, subject: str, reason: str, resource: str, action: str) -> None:
        if self._audit:
            self._audit.append(
                {
                    "cockpit": "c3",
                    "decision": "deny",
                    "sub": subject,
                    "reason": reason,
                    "resource": resource,
                    "action": action,
                }
            )

    def authorize(self, ticket2: str, resource: str, action: str) -> str:
        try:
            claims = self._verifier.verify(ticket2)
        except SecurityError as exc:
            self._deny("unknown", "bad_ticket", resource, action)
            raise exc
        allowed = any(
            rule.scope in claims.scope
            and rule.action == action
            and rule.audience == claims.sub
            and self._matches(rule.resource, resource)
            for rule in self._rules
        )
        if not allowed:
            self._deny(claims.sub, "policy_refused", resource, action)
            raise SecurityError("Action refusée par la politique.")
        capability = self._issuer.issue(
            claims.sub,
            [f"{action}:{resource}"],
            extra={"resource": resource, "action": action},
        )
        if self._audit:
            self._audit.append(
                {
                    "cockpit": "c3",
                    "decision": "grant",
                    "sub": claims.sub,
                    "resource": resource,
                    "action": action,
                }
            )
        return capability


class CapabilityGate:
    """Service interne : n'exécute que sur capacité valide émise par C3."""

    def __init__(
        self,
        verifier_cap: TicketVerifier,
        providers: Mapping[tuple[str, str], Callable[[], Any]],
    ) -> None:
        if verifier_cap.stage != "cap":
            raise ValueError("Le service doit vérifier des capacités d'étape cap.")
        self._verifier = verifier_cap
        self._providers = dict(providers)

    def execute(self, capability: str, resource: str, action: str) -> Any:
        claims = self._verifier.verify(
            capability, required_scope=(f"{action}:{resource}",)
        )
        if claims.extra.get("resource") != resource or claims.extra.get("action") != action:
            raise SecurityError("Capacité hors ressource.")
        provider = self._providers.get((resource, action))
        if provider is None:
            raise SecurityError("Ressource inconnue.")
        return provider()


class GateSas:
    """Porte unique : aucune clé, aucun secret, ne parle qu'à C1."""

    def __init__(self, firewall: AntiBotFirewall, cockpit1: Cockpit1) -> None:
        self._firewall = firewall
        self._cockpit1 = cockpit1

    def challenge(self, client_id: str) -> str:
        return self._firewall.issue_challenge(client_id)

    def submit(self, client_id: str, challenge: str, nonce: str) -> str:
        # Seule transition possible depuis la porte : vers C1.
        return self._cockpit1.identify(client_id, challenge, nonce)
