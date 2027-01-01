"""Mise en service Roomba exposée par le site Companion (logique testable).

Ce module contient l'état en mémoire (dernier scan, dernier job), la
validation stricte des requêtes, le verrou anti-concurrence (un seul job de
mise en service à la fois) et les appels à ``roomba_setup``. Les routes HTTP
et le contrôle ``admin``/CSRF restent dans ``server.py``.

Règles de sécurité :
* aucun secret (PSK Wi-Fi, mot de passe local Roomba) n'apparaît dans les
  réponses, les événements d'audit ou les journaux ;
* le PSK n'est conservé que dans une mémoire de contexte éphémère du job et
  effacé à la fin ;
* les tests injectent une fabrique d'adaptateurs simulés via
  ``set_adapters_factory`` : aucun accès réseau réel n'est alors effectué.
"""

from __future__ import annotations

import copy
import json
import re
import secrets
import threading
import time
from typing import Any, Callable, Optional

from app.devices import roomba, roomba_setup
from app.interface.companion import audit

SCAN_TIMEOUT_DEFAULT = 8.0
SCAN_TIMEOUT_MAX = 15.0  # borne dure exigée pour le scan HTTP
PASSWORD_ENCODINGS = ("auto", "plain", "hex")
TARGET_BLID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SENSITIVE_KEY_PARTS = ("password", "passwd", "passphrase", "psk", "secret", "token")

_STATE_PROGRESS = {
    "idle": 0,
    "lan_scan": 10,
    "lan_verify": 20,
    "needs_setup_mode": 20,
    "needs_credentials": 20,
    "enter_setup_ap": 30,
    "setup_discovery": 40,
    "compatibility": 45,
    "provision_password": 55,
    "provision_wifi": 65,
    "restore_home": 80,
    "home_rediscovery": 90,
    "verify_local": 95,
    "done": 100,
    "dry_run": 100,
    "unsupported": 100,
    "failed": 100,
}

_STATE_MESSAGES = {
    "idle": "Préparation…",
    "lan_scan": "Recherche de la Roomba sur le réseau local…",
    "lan_verify": "Vérification de la Roomba détectée…",
    "needs_setup_mode": "En attente du mode configuration de la Roomba…",
    "needs_credentials": "Identifiants locaux Roomba requis…",
    "enter_setup_ap": "Bascule vers le réseau de configuration de la Roomba…",
    "setup_discovery": "Recherche de la Roomba sur son réseau de configuration…",
    "compatibility": "Vérification de compatibilité de la Roomba…",
    "provision_password": "Configuration du mot de passe local de la Roomba…",
    "provision_wifi": "Envoi des réglages Wi-Fi à la Roomba…",
    "restore_home": "Retour au réseau Wi-Fi maison…",
    "home_rediscovery": "Recherche de la Roomba sur le réseau maison…",
    "verify_local": "Vérification de la connexion locale à la Roomba…",
    "done": "Roomba prête.",
    "dry_run": "Simulation terminée.",
    "unsupported": "Modèle de Roomba non pris en charge.",
    "failed": "Échec de la mise en service Roomba.",
}


class RoombaApiError(Exception):
    """Erreur HTTP courte et générique, jamais de détail sensible."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = int(status)
        self.message = str(message)


# ---------------------------------------------------------------------------
# Expurgation / validation
# ---------------------------------------------------------------------------


def _scrub(value: Any, secrets_list: list[str]) -> Any:
    """Retirer les clés sensibles et remplacer les secrets connus dans les textes."""
    if isinstance(value, str):
        out = value
        for secret in secrets_list:
            if secret:
                out = out.replace(secret, "***")
        return out
    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            lowered = key_text.lower()
            if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                continue
            clean[key_text] = _scrub(item, secrets_list)
        return clean
    if isinstance(value, (list, tuple)):
        return [_scrub(item, secrets_list) for item in value]
    return value


def _validate_target(value: Any, *, present: bool) -> str:
    if not present:
        return ""
    if not isinstance(value, str):
        raise RoombaApiError(400, "Identifiant Roomba invalide.")
    clean = value.strip()
    if not clean:
        return ""
    if not TARGET_BLID_RE.fullmatch(clean):
        raise RoombaApiError(400, "Identifiant Roomba invalide.")
    return clean


def _validate_ssid(value: Any, *, present: bool, required: bool) -> str:
    if not present:
        if required:
            raise RoombaApiError(400, "Nom du Wi-Fi manquant.")
        return ""
    if not isinstance(value, str):
        raise RoombaApiError(400, "Nom du Wi-Fi invalide.")
    if not value:
        if required:
            raise RoombaApiError(400, "Nom du Wi-Fi manquant.")
        return ""
    try:
        raw = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise RoombaApiError(400, "Nom du Wi-Fi invalide.") from exc
    if not 1 <= len(raw) <= 32:
        raise RoombaApiError(400, "Nom du Wi-Fi invalide.")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise RoombaApiError(400, "Nom du Wi-Fi invalide.")
    return value


def _validate_plan_payload(data: Any) -> tuple[str, str]:
    if not isinstance(data, dict):
        raise RoombaApiError(400, "Objet JSON attendu.")
    if set(data) - {"ssid", "target_blid"}:
        raise RoombaApiError(400, "Champ inconnu.")
    ssid = _validate_ssid(data.get("ssid"), present="ssid" in data, required=False)
    target = _validate_target(data.get("target_blid"), present="target_blid" in data)
    return ssid, target


def _validate_onboarding_payload(data: Any) -> tuple[str, str, str, str]:
    if not isinstance(data, dict):
        raise RoombaApiError(400, "Objet JSON attendu.")
    allowed = {"confirm", "ssid", "psk", "target_blid", "password_encoding"}
    if set(data) - allowed:
        raise RoombaApiError(400, "Champ inconnu.")
    if data.get("confirm") is not True:
        raise RoombaApiError(400, "Confirmation administrateur requise.")
    ssid_raw = data.get("ssid")
    psk_raw = data.get("psk")
    if not isinstance(ssid_raw, str) or not isinstance(psk_raw, str):
        raise RoombaApiError(400, "Paramètres Wi-Fi invalides.")
    if len(ssid_raw) > 128 or len(psk_raw) > 128:
        raise RoombaApiError(400, "Paramètres Wi-Fi invalides.")
    try:
        ssid, psk = roomba_setup.validate_home_wifi(ssid_raw, psk_raw)
    except roomba_setup.RoombaSetupError as exc:
        raise RoombaApiError(400, "Paramètres Wi-Fi invalides.") from exc
    target = _validate_target(data.get("target_blid"), present="target_blid" in data)
    encoding_raw = data.get("password_encoding", "auto")
    if not isinstance(encoding_raw, str) or encoding_raw not in PASSWORD_ENCODINGS:
        raise RoombaApiError(400, "Encodage de mot de passe invalide.")
    return ssid, psk, target, encoding_raw


def _audit_target(*candidates: Any) -> str:
    for candidate in candidates:
        text = str(candidate or "").strip()
        if text:
            return text[:64]
    return "auto"


def _steps_from_report(public_report: dict[str, Any], final_state: str) -> list[str]:
    steps: list[str] = []
    events = public_report.get("events")
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict) or event.get("event") != "state":
                continue
            value = event.get("state")
            if isinstance(value, str) and value and value not in steps:
                steps.append(value)
    if final_state and final_state not in steps:
        steps.append(final_state)
    return steps


# ---------------------------------------------------------------------------
# Métadonnées locales (jamais de mot de passe)
# ---------------------------------------------------------------------------


def _load_credential_metadata(devices: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Lister blid/nom/modèle/ip des identifiants enregistrés, sans secret."""
    try:
        path = roomba.credentials_path()
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    scan_by_blid: dict[str, dict[str, Any]] = {}
    for item in devices:
        if not isinstance(item, dict):
            continue
        key = str(item.get("blid") or item.get("id") or "").strip().lower()
        if key:
            scan_by_blid[key] = item
    entries: list[dict[str, str]] = []
    for key, raw in data.items():
        if not isinstance(raw, dict):
            continue
        blid = str(raw.get("blid") or key or "").strip()[:64]
        if not blid:
            continue
        meta = scan_by_blid.get(blid.lower(), {})
        entries.append(
            {
                "blid": blid,
                "name": str(raw.get("name") or meta.get("name") or "")[:80],
                "model": str(raw.get("model") or meta.get("model") or "")[:80],
                "ip": str(raw.get("ip") or "")[:64],
            }
        )
    return sorted(entries, key=lambda item: item["blid"])


# ---------------------------------------------------------------------------
# Registre en mémoire
# ---------------------------------------------------------------------------


class RoombaRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._devices: list[dict[str, Any]] = []
        self._last_scan_at: Optional[float] = None
        self._job: Optional[dict[str, Any]] = None
        self._thread: Optional[threading.Thread] = None
        self._adapters_factory: Optional[Callable[[], Any]] = None

    # -- injection / remise à zéro (tests) --------------------------------

    def set_adapters_factory(self, factory: Optional[Callable[[], Any]]) -> None:
        if factory is not None and not callable(factory):
            raise TypeError("fabrique d'adaptateurs invalide")
        with self._lock:
            self._adapters_factory = factory

    def reset(self) -> None:
        with self._lock:
            self._devices = []
            self._last_scan_at = None
            self._job = None
            self._thread = None
            self._adapters_factory = None

    def _build_adapters(self) -> Any:
        factory = self._adapters_factory
        if factory is not None:
            return factory()
        try:
            return roomba_setup._production_adapters()  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            raise RoombaApiError(503, "Adaptateurs Roomba indisponibles.") from exc

    # -- scan --------------------------------------------------------------

    def run_scan(self, *, timeout: float = SCAN_TIMEOUT_DEFAULT, account: Any = None) -> dict[str, Any]:
        try:
            bounded = float(timeout)
        except (TypeError, ValueError):
            bounded = SCAN_TIMEOUT_DEFAULT
        bounded = max(0.05, min(SCAN_TIMEOUT_MAX, bounded))
        try:
            adapters = self._build_adapters()
            report = adapters.scanner.scan(timeout=bounded)
            public = report.to_public_dict()
            devices = [roomba_setup.public_device(item) for item in report.devices]
            public["devices"] = devices
            public["count"] = len(devices)
            with self._lock:
                self._devices = copy.deepcopy(devices)
                self._last_scan_at = time.time()
            target = devices[0].get("blid") if len(devices) == 1 else ""
            if not target:
                target = f"{len(devices)} appareils" if devices else "aucun"
            audit.log_event(
                "roomba.scan",
                account=account,
                target=_audit_target(target),
                outcome="ok",
                detail={"count": len(devices)},
            )
            return {"ok": True, **public}
        except RoombaApiError:
            audit.log_event("roomba.scan", account=account, target="auto", outcome="error")
            raise
        except Exception as exc:  # noqa: BLE001
            audit.log_event("roomba.scan", account=account, target="auto", outcome="error")
            raise RoombaApiError(503, "Scan Roomba indisponible.") from exc

    # -- plan dry-run ------------------------------------------------------

    def run_plan(self, data: Any, *, account: Any = None) -> dict[str, Any]:
        ssid, target = _validate_plan_payload(data)
        try:
            adapters = self._build_adapters()
            config = roomba_setup.OnboardingConfig(
                dry_run=True,
                target_blid=target,
            )
            onboarding = roomba_setup.RoombaOnboarding(adapters, config)
            report = onboarding.run(home_ssid=ssid)
            public = _scrub(report.to_public_dict(), [])
            device = public.get("device") if isinstance(public.get("device"), dict) else {}
            audit.log_event(
                "roomba.plan",
                account=account,
                target=_audit_target(device.get("blid"), target),
                outcome=str(report.state.value)[:20],
                detail={"state": report.state.value, "ok": bool(report.ok), "dry_run": True},
            )
            return public
        except RoombaApiError:
            audit.log_event(
                "roomba.plan",
                account=account,
                target=_audit_target(target),
                outcome="error",
            )
            raise
        except Exception as exc:  # noqa: BLE001
            audit.log_event(
                "roomba.plan",
                account=account,
                target=_audit_target(target),
                outcome="error",
            )
            raise RoombaApiError(503, "Planification Roomba indisponible.") from exc

    # -- job de mise en service -------------------------------------------

    def start_onboarding(self, data: Any, *, account: Any = None) -> dict[str, Any]:
        ssid, psk, target, encoding = _validate_onboarding_payload(data)
        with self._lock:
            running = self._job is not None and self._job.get("state") == "running"
            if running:
                job_id = ""
            else:
                job_id = secrets.token_hex(8)
                self._job = {
                    "id": job_id,
                    "state": "running",
                    "progress": 0,
                    "message": _STATE_MESSAGES["idle"],
                    "steps": [],
                    "report": None,
                    "ok": None,
                    "reason_code": "",
                    "action_required": "",
                    "device": None,
                    "started_at": time.time(),
                    "finished_at": None,
                }
                self._thread = None
        if not job_id:
            audit.log_event(
                "roomba.onboarding.refused",
                account=account,
                target=_audit_target(target),
                outcome="conflit",
            )
            raise RoombaApiError(409, "Une mise en service Roomba est déjà en cours.")

        audit.log_event(
            "roomba.onboarding.start",
            account=account,
            target=_audit_target(target),
            outcome="demarre",
            detail={"job_id": job_id},
        )
        # Le PSK ne vit que dans ce contexte éphémère, vidé dans le finally du job.
        context: dict[str, Any] = {"psk": psk}
        thread = threading.Thread(
            target=self._run_job,
            kwargs={
                "job_id": job_id,
                "ssid": ssid,
                "context": context,
                "target_blid": target,
                "password_encoding": encoding,
                "account": account,
            },
            name="roomba-onboarding-" + job_id,
            daemon=True,
        )
        with self._lock:
            if self._job is not None and self._job.get("id") == job_id:
                self._thread = thread
        thread.start()
        return {"job_id": job_id, "state": "running"}

    def _job_matches(self, job_id: str) -> bool:
        return self._job is not None and self._job.get("id") == job_id

    def _record_state_locked(self, job_id: str, state_value: str, secret: str) -> None:
        if not self._job_matches(job_id) or not state_value:
            return
        job = self._job
        assert job is not None
        if state_value not in job["steps"]:
            job["steps"].append(state_value)
        progress = _STATE_PROGRESS.get(state_value)
        if progress is not None:
            job["progress"] = max(int(job["progress"]), int(progress))
        message = _STATE_MESSAGES.get(state_value)
        if message:
            job["message"] = _scrub(message, [secret])
            # Le message de l'état courant est public et court.

    def _set_message_locked(self, job_id: str, message: str, secret: str) -> None:
        if not self._job_matches(job_id):
            return
        job = self._job
        assert job is not None
        clean = str(_scrub(message, [secret]))[:300]
        if clean:
            job["message"] = clean

    def _finish_job_locked(
        self,
        job_id: str,
        *,
        state: str,
        ok: bool,
        message: str,
        reason_code: str,
        action_required: str,
        device: Optional[dict[str, Any]],
        report: dict[str, Any],
        steps: list[str],
    ) -> None:
        if not self._job_matches(job_id):
            return
        job = self._job
        assert job is not None
        job["state"] = str(state or "failed")
        job["progress"] = 100
        job["message"] = str(message or _STATE_MESSAGES.get(job["state"], ""))[:300]
        job["steps"] = list(steps) if steps else list(job["steps"])
        if job["state"] and job["state"] not in job["steps"]:
            job["steps"].append(job["state"])
        job["report"] = copy.deepcopy(report)
        job["ok"] = bool(ok)
        job["reason_code"] = str(reason_code or "")[:64]
        job["action_required"] = str(action_required or "")[:300]
        job["device"] = copy.deepcopy(device) if isinstance(device, dict) else None
        job["finished_at"] = time.time()

    def _run_job(
        self,
        *,
        job_id: str,
        ssid: str,
        context: dict[str, Any],
        target_blid: str,
        password_encoding: str,
        account: Any,
    ) -> None:
        psk = str(context.get("psk") or "")
        secrets_list = [psk] if psk else []
        adapters: Any = None
        report: Any = None
        internal_failure = False
        try:
            with self._lock:
                self._set_message_locked(job_id, "Préparation de la mise en service…", psk)
                if self._job_matches(job_id):
                    self._job["progress"] = max(int(self._job["progress"]), 2)

            def on_event(event: dict[str, Any]) -> None:
                try:
                    kind = str(event.get("event") or "")
                    if kind == "state":
                        state_value = str(event.get("state") or "")
                        with self._lock:
                            self._record_state_locked(job_id, state_value, psk)
                    elif kind == "action_required":
                        action = str(event.get("action") or "")
                        if action:
                            with self._lock:
                                self._set_message_locked(job_id, action, psk)
                except Exception:  # noqa: BLE001 - observateur ne doit pas casser le job
                    pass

            try:
                adapters = self._build_adapters()
                config = roomba_setup.OnboardingConfig(
                    dry_run=False,
                    target_blid=target_blid,
                    wifi_password_encoding=password_encoding,
                )
                onboarding = roomba_setup.RoombaOnboarding(adapters, config, event_sink=on_event)
                report = onboarding.run(home_ssid=ssid, home_psk=psk, confirm=True)
            except Exception:  # noqa: BLE001 - détail jamais exposé
                internal_failure = True

            if report is not None:
                public_report = report.to_public_dict()
                try:
                    device_obj = public_report.get("device") if isinstance(public_report, dict) else None
                    if isinstance(device_obj, dict) and adapters is not None:
                        blid = str(device_obj.get("blid") or device_obj.get("id") or "").strip()
                        if blid:
                            stored = adapters.store.load(blid)
                            if isinstance(stored, dict) and stored.get("password"):
                                secrets_list.append(str(stored["password"]))
                except Exception:  # noqa: BLE001 - expurgation best effort supplémentaire
                    pass
                public_report = _scrub(public_report, secrets_list)
                if not isinstance(public_report, dict):
                    public_report = {}
                final_state = str(getattr(getattr(report, "state", None), "value", "failed"))
                ok = bool(getattr(report, "ok", False))
                message = str(public_report.get("message") or "")
                action_required = str(public_report.get("action_required") or "")
                if not message:
                    message = action_required or _STATE_MESSAGES.get(final_state, "")
                reason_code = str(public_report.get("reason_code") or "")
                device = public_report.get("device") if isinstance(public_report.get("device"), dict) else None
                steps = _steps_from_report(public_report, final_state)
                with self._lock:
                    self._finish_job_locked(
                        job_id,
                        state=final_state,
                        ok=ok,
                        message=message,
                        reason_code=reason_code,
                        action_required=action_required,
                        device=device,
                        report=public_report,
                        steps=steps,
                    )
                audit.log_event(
                    "roomba.onboarding.done",
                    account=account,
                    target=_audit_target(
                        device.get("blid") if isinstance(device, dict) else "",
                        target_blid,
                    ),
                    outcome=final_state[:20],
                    detail={
                        "job_id": job_id,
                        "state": final_state,
                        "ok": ok,
                        "provisioned": bool(public_report.get("provisioned")),
                        "reason_code": reason_code[:64],
                    },
                )
            else:
                internal_failure = True

            if internal_failure or report is None:
                final_state = "failed"
                message = "Erreur interne de la mise en service Roomba."
                reason_code = "internal_error"
                public_report = {
                    "state": final_state,
                    "ok": False,
                    "dry_run": False,
                    "simulated": False,
                    "provisioned": False,
                    "reason_code": reason_code,
                    "message": message,
                    "action_required": "",
                    "next_step": "",
                    "planned_steps": [],
                    "device": None,
                    "warnings": [],
                    "events": [],
                }
                with self._lock:
                    self._finish_job_locked(
                        job_id,
                        state=final_state,
                        ok=False,
                        message=message,
                        reason_code=reason_code,
                        action_required="",
                        device=None,
                        report=public_report,
                        steps=["failed"],
                    )
                audit.log_event(
                    "roomba.onboarding.done",
                    account=account,
                    target=_audit_target(target_blid),
                    outcome="failed",
                    detail={"job_id": job_id, "state": "failed", "reason_code": reason_code},
                )
        finally:
            # Effacer la référence au PSK dès la fin du job.
            context.clear()
            psk = ""
            secrets_list.clear()

    # -- lecture / statut --------------------------------------------------

    def get_onboarding_job(self) -> Optional[dict[str, Any]]:
        with self._lock:
            if self._job is None:
                return None
            return copy.deepcopy(self._job)

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            devices = copy.deepcopy(self._devices)
            last_scan_at = self._last_scan_at
            job = self._job
            summary = None
            if job is not None:
                summary = {
                    "id": job["id"],
                    "state": job["state"],
                    "progress": int(job["progress"]),
                    "message": job["message"],
                }
        credentials = _load_credential_metadata(devices)
        return {
            "devices": devices,
            "credentials": credentials,
            "job": summary,
            "last_scan_at": last_scan_at,
        }

    def wait_for_job(self, timeout: float = 5.0, poll: float = 0.01) -> Optional[dict[str, Any]]:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            job = self.get_onboarding_job()
            if job is None or job.get("state") != "running":
                return job
            if time.monotonic() >= deadline:
                return job
            time.sleep(max(0.001, min(0.05, float(poll))))


_REGISTRY = RoombaRegistry()


# ---------------------------------------------------------------------------
# API publique du module (utilisée par server.py et les tests)
# ---------------------------------------------------------------------------


def set_adapters_factory(factory: Optional[Callable[[], Any]]) -> None:
    _REGISTRY.set_adapters_factory(factory)


def reset_state() -> None:
    _REGISTRY.reset()


def run_scan(*, timeout: float = SCAN_TIMEOUT_DEFAULT, account: Any = None) -> dict[str, Any]:
    return _REGISTRY.run_scan(timeout=timeout, account=account)


def run_plan(data: Any, *, account: Any = None) -> dict[str, Any]:
    return _REGISTRY.run_plan(data, account=account)


def start_onboarding(data: Any, *, account: Any = None) -> dict[str, Any]:
    return _REGISTRY.start_onboarding(data, account=account)


def get_onboarding_job() -> Optional[dict[str, Any]]:
    return _REGISTRY.get_onboarding_job()


def get_status() -> dict[str, Any]:
    return _REGISTRY.get_status()


def wait_for_job(timeout: float = 5.0, poll: float = 0.01) -> Optional[dict[str, Any]]:
    return _REGISTRY.wait_for_job(timeout=timeout, poll=poll)
