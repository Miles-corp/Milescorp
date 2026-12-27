"""Routeur de demandes MILES : classification et politique hybride local/cloud.

Deux couches complémentaires :

1. Classification déterministe rapide/approfondi (Q1), activée uniquement via
   l'environnement ``MILES_ROUTER=1`` dans la CLI (désactivée par défaut).
2. Politique de routage par capacité (``choisir_route`` / ``RoutingProvider``) :
   tâche courte/simple → modèle local ; tâche longue/complexe (code, outils,
   raisonnement, multitâche) → cloud préféré ; fournisseur ou mode forcé
   respecté (``local`` / ``api``) ; repli local annoncé si aucun cloud n'est
   disponible ou si le quota est épuisé.

Aucune clé, aucun secret dans le module. Toute décision est toujours rendue
visible / journalisée (règle DEC-005 : aucun basculement silencieux).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Sequence

from app.ai_providers.base import AIProvider, AIProviderError

logger = logging.getLogger("miles.routing")

#: Variable d'activation (désactivé par défaut).
ROUTER_ENV = "MILES_ROUTER"

#: Variable de mode de routage : auto (défaut), local, api/cloud.
ROUTING_MODE_ENV = "MILES_ROUTING_MODE"

MODE_AUTO = "auto"
MODE_LOCAL = "local"
MODE_API = "api"

#: Rôles de fournisseurs configurables (noms de cible).
RAPIDE_ROLE = "rapide"
APPROFONDI_ROLE = "approfondi"

#: Mots-clés de classification (déterministe, sans appel réseau).
DEEP_MARKERS: tuple[str, ...] = (
    "analyse", "analyser", "comparer", "compare", "recherche", "explorer",
    "architect", "refactor", "implémente", "implemente", "implantation",
    "démontre", "demontrer", "prouve", "étudie", "etudie", "diagnostique",
    "diagnostiquer", "audite", "audit", "revue", "specification", "spécification",
    "architecture", "étude", "etude", "conception", "design", "test complet",
    "planifie", "planifier", "stratégie", "strategie",
)
FAST_MARKERS: tuple[str, ...] = (
    "résume", "resume", "résumé", "resume court", "traduis", "liste",
    "définition", "definition", "orthographe", "corrige", "corriger",
    "format", "convertis", "convertir", "réponds rapidement", "en un mot",
    "code postal",
)

#: Expressions rapides ambiguës qui contiennent un marqueur de capacité
#: (ex. « code postal » contient « code ») : retirées avant la détection des
#: capacités pour ne pas classer la demande en approfondi.
_FAST_AMBIGUS: tuple[str, ...] = ("code postal",)
#: Seuil de longueur (caractères) : au-delà, demande approfondie.
LONGUEUR_APPROFONDI: int = 400

#: Capacités qui orientent une demande vers le cloud (préférence, annoncée).
CAPACITES: tuple[str, ...] = ("code", "outils", "raisonnement", "multitache")

#: Marqueurs déterministes par capacité (détection par mot entier).
_MARQUEURS_CAPACITES: dict[str, tuple[str, ...]] = {
    "code": (
        "code", "coder", "programme", "programmation", "fonction", "script",
        "python", "javascript", "typescript", "html", "css", "sql", "regex",
        "bug", "debug", "débogue", "deboguer", "traceback", "exception",
        "compile", "compiler", "algorithme", "api", "classe", "refactor",
        "refactorise", "refactoriser", "implémente", "implemente",
        "implémenter", "implementer",
    ),
    "outils": (
        "outil", "outils", "commande", "terminal", "shell", "fichier",
        "fichiers", "dossier", "dossiers", "exécute", "execute", "exécuter",
        "executer", "lancer", "installe", "installer", "configure",
        "configurer", "déploie", "deployer", "télécharge", "telecharge",
        "ouvre le fichier", "lis le fichier", "modifie le fichier",
        "crée un fichier", "cree un fichier",
    ),
    "raisonnement": (
        "analyse", "analyser", "raisonne", "raisonnement", "raisonner",
        "logique", "compare", "comparer", "comparaison", "démontre",
        "demontre", "démontrer", "demontrer", "prouve", "prouver",
        "évalue", "evaluer", "audit", "audite", "auditer", "diagnostique",
        "diagnostiquer", "stratégie", "strategie", "planifie", "planifier",
        "architecture", "conception", "design", "étude", "etude",
        "synthèse", "synthese", "critique", "optimise", "optimiser",
        "pourquoi", "étape par étape", "etape par etape", "pas à pas",
        "pas a pas", "specification", "spécification",
    ),
    "multitache": (
        "multitâche", "multitache", "plusieurs tâches", "plusieurs taches",
        "plusieurs choses", "en parallèle", "en parallele",
        "en même temps", "en meme temps", "orchestre", "orchestrer",
        "coordonne", "coordonner", "plan d'action", "plan d’action",
    ),
}

_RE_LISTE_NUMEROTEE = re.compile(r"(?m)^\s*\d+[.)]\s+")


def _contient_marqueur(texte_minuscule: str, marqueur: str) -> bool:
    """Chercher un marqueur comme mot/expression entière (évite « décoder »)."""
    motif = r"(?<!\w)" + re.escape(marqueur) + r"(?!\w)"
    return re.search(motif, texte_minuscule) is not None


def capacites_detectees(texte: str) -> list[str]:
    """Capacités requises détectées de façon déterministe, sans réseau."""
    brut = str(texte or "")
    bas = brut.lower()
    for expression in _FAST_AMBIGUS:
        bas = bas.replace(expression, " ")
    trouvees: set[str] = set()
    for capacite, marqueurs in _MARQUEURS_CAPACITES.items():
        if any(_contient_marqueur(bas, m) for m in marqueurs):
            trouvees.add(capacite)
    # Multitâche structurel : plusieurs questions ou liste numérotée.
    if bas.count("?") >= 2 or _RE_LISTE_NUMEROTEE.search(brut):
        trouvees.add("multitache")
    return [c for c in CAPACITES if c in trouvees]


def router_actif() -> bool:
    """Le routeur n'est actif que si MILES_ROUTER=1 (désactivé par défaut)."""
    return os.environ.get(ROUTER_ENV, "").strip() == "1"


def _nettoyer_option(texte: str) -> tuple[str, str | None]:
    """Extraire l'option forcée /fast ou /deep et retourner (texte, option)."""
    mots = texte.strip().split(" ", 1)
    if not mots:
        return "", None
    premiere = mots[0].lower()
    reste = mots[1] if len(mots) > 1 else ""
    if premiere in ("/fast", "/f"):
        return reste.strip(), "fast"
    if premiere in ("/deep", "/d"):
        return reste.strip(), "deep"
    return texte, None


def classifier(texte: str) -> dict:
    """Classer une demande en « rapide » ou « approfondi » (déterministe).

    Retourne un dict {choice, reason, reason_code, clean} :
    - choice : "rapide" ou "approfondi"
    - reason : libellé court, sans secret
    - reason_code : identifiant stable pour les journaux
    - clean : texte sans l'option /fast|/deep éventuelle
    """
    clean, option = _nettoyer_option(texte)
    capacites = capacites_detectees(clean)

    def _decision(choice: str, reason: str, reason_code: str) -> dict:
        return {
            "choice": choice,
            "reason": reason,
            "reason_code": reason_code,
            "clean": clean,
            "capacites": capacites,
            "complexe": choice == APPROFONDI_ROLE,
        }

    if option == "fast":
        return _decision(RAPIDE_ROLE, "option /fast forcée", "opt_fast")
    if option == "deep":
        return _decision(APPROFONDI_ROLE, "option /deep forcée", "opt_deep")

    bas = clean.lower()
    if len(clean) >= LONGUEUR_APPROFONDI:
        return _decision(APPROFONDI_ROLE, "demande longue", "longueur")
    if any(m in bas for m in DEEP_MARKERS):
        return _decision(APPROFONDI_ROLE, "mot-clé approfondi", "motcle_deep")
    if capacites:
        # Les capacités (code, outils, raisonnement, multitâche) sont des
        # indices déterministes de complexité, en plus des mots-clés Q1.
        return _decision(APPROFONDI_ROLE, "capacité complexe", "capacite")
    if any(m in bas for m in FAST_MARKERS):
        return _decision(RAPIDE_ROLE, "mot-clé rapide", "motcle_fast")
    return _decision(RAPIDE_ROLE, "défaut", "defaut")


def cible(role: str, settings) -> str | None:
    """Nom de la cible pour un rôle, ou None si indisponible.

    Rôles configurables via settings : ``router_rapide`` et
    ``router_approfondi`` (None = non configuré → indisponible).
    """
    cle = "router_rapide" if role == RAPIDE_ROLE else "router_approfondi"
    nom = str(settings.get(cle, "") or "").strip()
    return nom or None


def rendre_compte(decision: dict, nom_fournisseur_actif: str, settings) -> str:
    """Ligne de report à afficher TOUJOURS à l'utilisateur.

    Exemples :
      [routeur : rapide -> flash-local]
      [routeur : approfondi -> non disponible]  + explication honnête
    """
    role = decision["choice"]
    if role == RAPIDE_ROLE:
        nom = cible(RAPIDE_ROLE, settings) or nom_fournisseur_actif
        return f"[routeur : rapide -> {nom} ({decision['reason']})]"
    # Approfondi : si le rôle n'est pas configuré, le dire — ne JAMAIS
    # prétendre l'avoir utilisé.
    nom = cible(APPROFONDI_ROLE, settings)
    if nom is None:
        return ("[routeur : approfondi -> non disponible] "
                f"rôle approfondi non configuré ({decision['reason']}), "
                "aucune réponse ne sera présentée comme approfondie.")
    return f"[routeur : approfondi -> {nom} ({decision['reason']})]"


def journaliser(decision: dict) -> None:
    """Journaliser le choix de classification (aucun secret : choix + raison)."""
    logger.info(
        "routeur: classement '%s' (%s)",
        decision["choice"], decision["reason_code"],
    )


def _normaliser_mode(mode: str | None) -> str:
    """Normaliser le mode de routage : auto, local ou api (cloud)."""
    brut = mode if mode is not None else os.environ.get(ROUTING_MODE_ENV, "")
    valeur = str(brut or "").strip().lower()
    if valeur in ("local", "locale"):
        return MODE_LOCAL
    if valeur in ("api", "cloud", "remote", "distant"):
        return MODE_API
    return MODE_AUTO


def _normaliser_clouds(cloud_disponibles: Sequence[str] | str | None) -> list[str]:
    if cloud_disponibles is None:
        return []
    if isinstance(cloud_disponibles, str):
        brut: Sequence[str] = [cloud_disponibles]
    else:
        brut = cloud_disponibles
    clouds: list[str] = []
    for item in brut:
        nom = str(item or "").strip().lower()
        if nom and nom not in clouds:
            clouds.append(nom)
    return clouds


def _resultat_route(
    decision: dict,
    *,
    mode: str,
    cible: str | None,
    fournisseur: str | None,
    forced: bool,
    fallback: bool,
    reason: str,
    reason_code: str,
) -> dict[str, Any]:
    return {
        "cible": cible,
        "fournisseur": fournisseur,
        "choice": decision["choice"],
        "complexe": bool(decision["complexe"]),
        "capacites": list(decision["capacites"]),
        "mode": mode,
        "forced": forced,
        "fallback": fallback,
        "reason": reason,
        "reason_code": reason_code,
        "clean": decision["clean"],
    }


def choisir_route(
    texte: str,
    *,
    mode: str | None = None,
    fournisseur_force: str | None = None,
    local_disponible: bool = True,
    cloud_disponibles: Sequence[str] | str | None = None,
    quota_restant: int | None = None,
    tokens_requis: int = 1,
) -> dict[str, Any]:
    """Politique de routage par capacité (pure, sans réseau ni secret).

    Règles :
    - tâche simple/courte → local s'il est disponible ;
    - tâche longue/complexe (code, outils, raisonnement, multitâche) → cloud
      préféré (premier de ``cloud_disponibles``, déjà filtré par le plan) ;
    - ``mode="local"`` force le local ; ``mode="api"`` (ou ``cloud``) force
      le cloud ; ``fournisseur_force`` nomme un fournisseur précis ;
    - si le cloud est indisponible ou le quota épuisé
      (``quota_restant < tokens_requis``) → repli local **annoncé** ;
    - si le local est forcé et indisponible, aucun cloud n'est utilisé
      silencieusement : cible ``None`` ;
    - si le local est indisponible pour une tâche simple, le cloud n'est
      utilisé qu'avec un motif explicite de repli (jamais silencieux).

    Returns:
        dict avec ``cible`` ("local", "cloud" ou None), ``fournisseur``,
        ``complexe``, ``capacites``, ``mode``, ``forced``, ``fallback``,
        ``reason``, ``reason_code`` et ``clean``.
    """
    decision = classifier(texte)
    capacites = list(decision["capacites"])
    complexe = bool(decision["complexe"])
    clouds = _normaliser_clouds(cloud_disponibles)
    local_ok = bool(local_disponible)
    mode_effectif = _normaliser_mode(mode)

    try:
        requis = max(1, int(tokens_requis))
    except (TypeError, ValueError):
        requis = 1
    if quota_restant is None:
        quota_ok = True
    else:
        try:
            restant = int(quota_restant)
        except (TypeError, ValueError):
            restant = 0
        quota_ok = restant >= requis

    force = str(fournisseur_force or "").strip().lower()

    # 1. Fournisseur explicitement forcé.
    if force in ("local", "locale"):
        if local_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible="local", fournisseur="local",
                forced=True, fallback=False, reason="fournisseur local forcé",
                reason_code="force_local",
            )
        return _resultat_route(
            decision, mode=mode_effectif, cible=None, fournisseur=None,
            forced=True, fallback=False, reason="local forcé indisponible",
            reason_code="force_local_indisponible",
        )
    if force in ("api", "cloud", "remote", "distant"):
        mode_effectif = MODE_API
    elif force:
        if force in clouds and quota_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible="cloud", fournisseur=force,
                forced=True, fallback=False, reason="fournisseur forcé",
                reason_code="force_fournisseur",
            )
        if not local_ok:
            if force in clouds and not quota_ok:
                return _resultat_route(
                    decision, mode=mode_effectif, cible=None, fournisseur=None,
                    forced=True, fallback=False,
                    reason="quota épuisé, fournisseur forcé indisponible",
                    reason_code="quota_epuise_sans_local",
                )
            return _resultat_route(
                decision, mode=mode_effectif, cible=None, fournisseur=None,
                forced=True, fallback=False,
                reason="fournisseur forcé indisponible et local indisponible",
                reason_code="aucun_fournisseur",
            )
        if force in clouds and not quota_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible="local", fournisseur="local",
                forced=True, fallback=True,
                reason="quota épuisé, repli local",
                reason_code="repli_local_quota",
            )
        return _resultat_route(
            decision, mode=mode_effectif, cible="local", fournisseur="local",
            forced=True, fallback=True,
            reason="fournisseur forcé indisponible, repli local",
            reason_code="repli_local_fournisseur_indisponible",
        )

    # 2. Mode forcé LOCAL.
    if mode_effectif == MODE_LOCAL:
        if local_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible="local", fournisseur="local",
                forced=True, fallback=False, reason="mode local forcé",
                reason_code="force_local",
            )
        return _resultat_route(
            decision, mode=mode_effectif, cible=None, fournisseur=None,
            forced=True, fallback=False, reason="mode local forcé, local indisponible",
            reason_code="force_local_indisponible",
        )

    # 3. Mode forcé API/CLOUD.
    if mode_effectif == MODE_API:
        if clouds and quota_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible="cloud", fournisseur=clouds[0],
                forced=True, fallback=False, reason="mode API forcé",
                reason_code="force_api",
            )
        if local_ok:
            if clouds and not quota_ok:
                return _resultat_route(
                    decision, mode=mode_effectif, cible="local", fournisseur="local",
                    forced=True, fallback=True,
                    reason="quota épuisé, repli local",
                    reason_code="repli_local_quota",
                )
            return _resultat_route(
                decision, mode=mode_effectif, cible="local", fournisseur="local",
                forced=True, fallback=True,
                reason="aucun cloud disponible, repli local",
                reason_code="repli_local_sans_cloud",
            )
        if clouds and not quota_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible=None, fournisseur=None,
                forced=True, fallback=False, reason="quota épuisé et local indisponible",
                reason_code="quota_epuise_sans_local",
            )
        return _resultat_route(
            decision, mode=mode_effectif, cible=None, fournisseur=None,
            forced=True, fallback=False, reason="aucun cloud disponible",
            reason_code="aucun_cloud_disponible",
        )

    # 4. Mode automatique : capacité puis disponibilité/quota.
    if complexe:
        if clouds and quota_ok:
            cap = capacites[0] if capacites else "complexe"
            return _resultat_route(
                decision, mode=mode_effectif, cible="cloud", fournisseur=clouds[0],
                forced=False, fallback=False,
                reason=decision["reason"], reason_code=f"cloud_{cap}",
            )
        if local_ok:
            if clouds and not quota_ok:
                return _resultat_route(
                    decision, mode=mode_effectif, cible="local", fournisseur="local",
                    forced=False, fallback=True,
                    reason="quota épuisé, repli local",
                    reason_code="repli_local_quota",
                )
            return _resultat_route(
                decision, mode=mode_effectif, cible="local", fournisseur="local",
                forced=False, fallback=True,
                reason="aucun cloud disponible, repli local",
                reason_code="repli_local_sans_cloud",
            )
        if clouds and not quota_ok:
            return _resultat_route(
                decision, mode=mode_effectif, cible=None, fournisseur=None,
                forced=False, fallback=False,
                reason="quota épuisé et local indisponible",
                reason_code="quota_epuise_sans_local",
            )
        return _resultat_route(
            decision, mode=mode_effectif, cible=None, fournisseur=None,
            forced=False, fallback=False, reason="aucun fournisseur disponible",
            reason_code="aucun_fournisseur",
        )

    if local_ok:
        return _resultat_route(
            decision, mode=mode_effectif, cible="local", fournisseur="local",
            forced=False, fallback=False, reason="tâche simple",
            reason_code="local_simple",
        )
    if clouds and quota_ok:
        return _resultat_route(
            decision, mode=mode_effectif, cible="cloud", fournisseur=clouds[0],
            forced=False, fallback=True,
            reason="local indisponible, repli cloud annoncé",
            reason_code="repli_cloud_local_indisponible",
        )
    if clouds and not quota_ok:
        return _resultat_route(
            decision, mode=mode_effectif, cible=None, fournisseur=None,
            forced=False, fallback=False,
            reason="local indisponible et quota cloud épuisé",
            reason_code="aucun_fournisseur",
        )
    return _resultat_route(
        decision, mode=mode_effectif, cible=None, fournisseur=None,
        forced=False, fallback=False,
        reason="local indisponible et aucun cloud disponible",
        reason_code="aucun_fournisseur",
    )


def rendre_compte_route(route: dict) -> str:
    """Ligne de compte rendu du routage par capacité (aucun secret)."""
    if route.get("cible") is None:
        return f"[routeur : aucun fournisseur ({route.get('reason', 'indisponible')})]"
    return (
        f"[routeur : {route['cible']} -> {route['fournisseur']} "
        f"({route.get('reason', '')})]"
    )


def journaliser_route(route: dict) -> None:
    """Journaliser la décision de routage (cible, motif ; jamais le texte)."""
    logger.info(
        "routeur: cible '%s' -> %s (%s)",
        route.get("cible"), route.get("fournisseur"), route.get("reason_code"),
    )


class RoutingProvider(AIProvider):
    """Orchestrateur hybride local/cloud implémentant ``AIProvider``.

    - ``local`` : fournisseur local (ex. Ollama) ou None ;
    - ``clouds`` : dict nom → fournisseur cloud, ordre = préférence ;
    - ``mode`` : ``auto``, ``local`` ou ``api`` (None = env MILES_ROUTING_MODE) ;
    - ``fournisseur_force`` : nom explicite ou ``local``/``api`` ;
    - ``quota_restant`` : entier ou callable sans argument renvoyant les
      tokens restants sur la période (échec du callable = 0, fail-closed).
    """

    def __init__(
        self,
        *,
        local: AIProvider | None = None,
        clouds: dict[str, AIProvider] | None = None,
        mode: str | None = None,
        fournisseur_force: str | None = None,
        quota_restant: Any = None,
    ) -> None:
        self._local = local
        self._clouds: dict[str, AIProvider] = {
            str(nom).strip().lower(): fournisseur
            for nom, fournisseur in (clouds or {}).items()
            if fournisseur is not None and str(nom).strip()
        }
        self._mode = mode
        self._fournisseur_force = fournisseur_force
        self._quota_restant = quota_restant
        self.derniere_route: dict[str, Any] | None = None

    @property
    def name(self) -> str:
        return "routeur hybride"

    def _quota(self) -> int | None:
        if callable(self._quota_restant):
            try:
                return self._quota_restant()
            except Exception:  # noqa: BLE001 — quota inconnu = cloud bloqué
                return 0
        return self._quota_restant

    def is_available(self) -> bool:
        return self._local is not None or bool(self._clouds)

    def choisir(self, texte: str) -> dict[str, Any]:
        """Calculer, mémoriser et journaliser la route pour un texte."""
        route = choisir_route(
            texte,
            mode=self._mode,
            fournisseur_force=self._fournisseur_force,
            local_disponible=self._local is not None,
            cloud_disponibles=list(self._clouds),
            quota_restant=self._quota(),
        )
        self.derniere_route = route
        journaliser_route(route)
        return route

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        route: dict[str, Any] | None = None,
    ) -> str:
        if route is None:
            texte = ""
            for message in reversed(messages or []):
                if str(message.get("role", "")) == "user":
                    texte = str(message.get("content", ""))
                    break
            if not texte and messages:
                texte = str(messages[-1].get("content", ""))
            route = self.choisir(texte)
        else:
            self.derniere_route = route
        if route.get("cible") is None:
            # Court-circuit : aucun fournisseur sous-jacent n'est appelé.
            raise AIProviderError(
                f"Aucun appel effectué : aucun fournisseur disponible "
                f"({route.get('reason', 'indisponible')})."
            )
        if route["cible"] == "local":
            fournisseur = self._local
        elif route["cible"] == "cloud":
            fournisseur = self._clouds.get(route["fournisseur"])
        else:
            fournisseur = None
        if fournisseur is None:
            raise AIProviderError(
                f"Aucun appel effectué : aucun fournisseur disponible "
                f"({route.get('reason', 'indisponible')})."
            )
        if route.get("cible") == "cloud":
            try:
                return fournisseur.chat(messages)
            except AIProviderError:
                if self._local is None:
                    raise
                route_repli = dict(route)
                route_repli.update(
                    cible="local",
                    fournisseur="local",
                    fallback=True,
                    reason="échec du fournisseur cloud, repli local",
                    reason_code="repli_local_echec_cloud",
                )
                self.derniere_route = route_repli
                journaliser_route(route_repli)
                return self._local.chat(messages)
        return fournisseur.chat(messages)
