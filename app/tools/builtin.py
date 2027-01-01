"""Registre par défaut des outils MILES.

Alimente :class:`~app.tools.registry.ToolRegistry` avec les seuls outils
réellement implémentés. Aucun outil fictif n'est déclaré.

Les outils enregistrés :

===========================  ========  =========================================
Identifiant                  Risque    Rôle
===========================  ========  =========================================
``status_read``              LOW       Référence d'état du moteur d'outils
``action_datetime``          LOW       Date et heure locales
``action_workdir``           LOW       Répertoire de travail courant
``action_list_files``        MEDIUM    Liste d'un répertoire autorisé (disque)
``action_read_file``         MEDIUM    Lecture bornée d'un fichier autorisé
``action_http_get``          MEDIUM    Lecture HTTP(S) bornée d'une URL publique
===========================  ========  =========================================

``action_list_files`` et ``action_read_file`` sont classés MEDIUM car ils
accèdent au système de fichiers : une confirmation humaine explicite est
donc exigée. La permission requise est ``lecture_systeme`` : aucune
permission nouvelle n'est introduite.

``action_http_get`` (priorité B — base des outils web) est classé MEDIUM
(lecture réseau externe) : confirmation humaine explicite et permission
dédiée ``reseau_lecture`` exigées. Il reste hors de ``READ_ONLY_TOOLS``
(pas d'usage autonome par une mission) et n'effectue que des GET bornés,
sans redirection ni accès aux adresses privées/locales hors allowlist de
test explicite.
"""

from __future__ import annotations

from app.tools.http_get import (
    DEFAULT_MAX_BYTES as HTTP_GET_DEFAULT_MAX_BYTES,
    DEFAULT_TIMEOUT as HTTP_GET_DEFAULT_TIMEOUT,
    HARD_MAX_BYTES as HTTP_GET_HARD_MAX_BYTES,
    MAX_TIMEOUT as HTTP_GET_MAX_TIMEOUT,
    MIN_MAX_BYTES as HTTP_GET_MIN_MAX_BYTES,
    MIN_TIMEOUT as HTTP_GET_MIN_TIMEOUT,
    action_http_get,
)
from app.tools.local_actions import (
    DEFAULT_MAX_READ_BYTES,
    HARD_MAX_READ_BYTES,
    MAX_LIST_DEPTH,
    MAX_NOTE_CHARS,
    datetime_handler,
    list_files_handler,
    read_file_handler,
    workdir_handler,
    write_note_handler,
)
from app.tools.miles_hardware import (
    MAX_HISTORY_LIMIT,
    actuator_status_handler,
    hardware_status_handler,
    list_sensors_handler,
    read_button_handler,
    read_distance_handler,
    read_motion_handler,
    sensor_history_handler,
)
from app.tools.roomba_tools import (
    roomba_list_handler,
    roomba_state_handler,
)
from app.tools.registry import ToolDefinition, ToolParameter, ToolRegistry
from app.tools.status_tool import status_tool_handler


def build_default_registry() -> ToolRegistry:
    """Construire le registre des outils disponibles dans MILES."""
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            tool_id="status_read",
            description=(
                "Consulter l'état de référence statique du moteur d'outils. "
                "Ces valeurs sont fixes : elles ne reflètent pas l'état en "
                "direct de l'instance en cours d'exécution."
            ),
            handler=status_tool_handler,
            parameters=(),
            risk_level="LOW",
            required_permissions=(),
            timeout_seconds=5,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_datetime",
            description="Afficher la date et l'heure locales.",
            handler=datetime_handler,
            parameters=(),
            risk_level="LOW",
            required_permissions=(),
            timeout_seconds=5,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_workdir",
            description="Afficher le répertoire de travail courant.",
            handler=workdir_handler,
            parameters=(),
            risk_level="LOW",
            required_permissions=(),
            timeout_seconds=5,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_list_files",
            description=(
                "Lister les fichiers d'un répertoire autorisé "
                "(racine du projet ou dossier data/)."
            ),
            handler=list_files_handler,
            parameters=(
                ToolParameter(
                    name="path",
                    type=str,
                    required=False,
                    description="Répertoire à lister, relatif à la racine du projet.",
                    is_path=True,
                ),
                ToolParameter(
                    name="depth",
                    type=int,
                    required=False,
                    description=(
                        "Profondeur de parcours (1 = le dossier seul, "
                        f"2 = un niveau de sous-dossiers, maximum {MAX_LIST_DEPTH})."
                    ),
                    min_value=1,
                    max_value=MAX_LIST_DEPTH,
                ),
            ),
            risk_level="MEDIUM",
            required_permissions=("lecture_systeme",),
            timeout_seconds=10,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_read_file",
            description=(
                "Lire le début d'un fichier texte autorisé. Les fichiers "
                "sensibles (.env, clés privées) sont refusés et la lecture "
                "est bornée."
            ),
            handler=read_file_handler,
            parameters=(
                ToolParameter(
                    name="path",
                    type=str,
                    required=True,
                    description="Fichier à lire, relatif à la racine du projet.",
                    is_path=True,
                ),
                ToolParameter(
                    name="max_bytes",
                    type=int,
                    required=False,
                    description=(
                        "Nombre maximal d'octets lus "
                        f"(entre 1024 et {HARD_MAX_READ_BYTES})."
                    ),
                    min_value=1024,
                    max_value=HARD_MAX_READ_BYTES,
                ),
            ),
            risk_level="MEDIUM",
            required_permissions=("lecture_systeme",),
            timeout_seconds=10,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_http_get",
            description=(
                "Lire le contenu texte borné d'une URL publique (GET "
                "uniquement, HTTPS obligatoire, redirections refusées, "
                "taille et délai bornés). Confirmation humaine exigée."
            ),
            handler=action_http_get,
            parameters=(
                ToolParameter(
                    name="url",
                    type=str,
                    required=True,
                    description=(
                        "URL http(s) publique à lire (HTTPS obligatoire hors "
                        "boucle locale explicitement autorisée en test)."
                    ),
                ),
                ToolParameter(
                    name="max_bytes",
                    type=int,
                    required=False,
                    description=(
                        "Taille maximale lue en octets "
                        f"(entre {HTTP_GET_MIN_MAX_BYTES} et "
                        f"{HTTP_GET_HARD_MAX_BYTES}, défaut "
                        f"{HTTP_GET_DEFAULT_MAX_BYTES})."
                    ),
                    min_value=HTTP_GET_MIN_MAX_BYTES,
                    max_value=HTTP_GET_HARD_MAX_BYTES,
                ),
                ToolParameter(
                    name="timeout",
                    type=int,
                    required=False,
                    description=(
                        "Délai maximal en secondes "
                        f"({HTTP_GET_MIN_TIMEOUT} à {HTTP_GET_MAX_TIMEOUT}, "
                        f"défaut {HTTP_GET_DEFAULT_TIMEOUT})."
                    ),
                    min_value=HTTP_GET_MIN_TIMEOUT,
                    max_value=HTTP_GET_MAX_TIMEOUT,
                ),
            ),
            risk_level="MEDIUM",
            required_permissions=("reseau_lecture",),
            timeout_seconds=HTTP_GET_MAX_TIMEOUT + 5,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="action_write_note",
            description=(
                "Écrire une note dans le répertoire autorisé data/notes "
                "(première action d'écriture de MILES). Écrasement interdit, "
                "chemin confiné, confirmation humaine exigée."
            ),
            handler=write_note_handler,
            parameters=(
                ToolParameter(
                    name="path",
                    type=str,
                    required=True,
                    description=(
                        "Note à créer, strictement sous data/notes "
                        "(extension .md ou .txt)."
                    ),
                    is_path=True,
                ),
                ToolParameter(
                    name="content",
                    type=str,
                    required=True,
                    description=(
                        "Contenu texte de la note "
                        f"(maximum {MAX_NOTE_CHARS} caractères)."
                    ),
                ),
            ),
            risk_level="MEDIUM",
            required_permissions=("ecriture_note",),
            timeout_seconds=10,
            read_only=False,
        )
    )

    # --- Matériel MILES_API (lecture seule, boucle locale) -----------------
    hardware_tools = (
        (
            "hardware_status",
            "Consulter l'état du connecteur matériel ESP32 (joignabilité, contrat, erreurs).",
            hardware_status_handler,
            (),
        ),
        (
            "list_sensors",
            "Lister les capteurs physiques disponibles dans MILES_API (identifiant, type, unité).",
            list_sensors_handler,
            (),
        ),
        (
            "read_distance",
            "Consulter la dernière mesure de distance du capteur VL53L3CX (validité et fraîcheur incluses).",
            read_distance_handler,
            (),
        ),
        (
            "read_motion",
            "Consulter la dernière mesure du capteur de mouvement PIR.",
            read_motion_handler,
            (),
        ),
        (
            "read_button",
            "Consulter la dernière mesure du bouton poussoir physique.",
            read_button_handler,
            (),
        ),
        (
            "actuator_status",
            "Consulter les diagnostics des actionneurs (LED, émetteur infrarouge).",
            actuator_status_handler,
            (),
        ),
    )
    for tool_id, description, handler, parameters in hardware_tools:
        registry.register(
            ToolDefinition(
                tool_id=tool_id,
                description=description,
                handler=handler,
                parameters=parameters,
                risk_level="LOW",
                required_permissions=("lecture_systeme",),
                timeout_seconds=8,
                read_only=True,
            )
        )

    registry.register(
        ToolDefinition(
            tool_id="roomba_list",
            description=(
                "Lister les aspirateurs Roomba configurés sur la box "
                "(nom, modèle, identifiant ; jamais de mot de passe)."
            ),
            handler=roomba_list_handler,
            parameters=(),
            risk_level="LOW",
            required_permissions=("lecture_systeme",),
            timeout_seconds=8,
            read_only=True,
        )
    )
    registry.register(
        ToolDefinition(
            tool_id="roomba_state",
            description=(
                "Lire l'état local d'un aspirateur Roomba configuré "
                "(batterie, mission, bac, réglages) sans secret."
            ),
            handler=roomba_state_handler,
            parameters=(
                ToolParameter(
                    name="blid",
                    type=str,
                    required=False,
                    description=(
                        "Identifiant de la Roomba (obligatoire si plusieurs "
                        "appareils configurés ; voir roomba_list)."
                    ),
                ),
            ),
            risk_level="LOW",
            required_permissions=("lecture_systeme",),
            timeout_seconds=12,
            read_only=True,
        )
    )

    registry.register(
        ToolDefinition(
            tool_id="sensor_history",
            description=(
                "Consulter l'historique borné d'un capteur physique MILES_API "
                "(identifiant obtenu avec list_sensors)."
            ),
            handler=sensor_history_handler,
            parameters=(
                ToolParameter(
                    name="sensor_id",
                    type=str,
                    required=True,
                    description="Identifiant du capteur (voir list_sensors).",
                ),
                ToolParameter(
                    name="limit",
                    type=int,
                    required=False,
                    description=(
                        "Nombre de mesures à retourner "
                        f"(1 à {MAX_HISTORY_LIMIT}, défaut 20)."
                    ),
                    min_value=1,
                    max_value=MAX_HISTORY_LIMIT,
                ),
            ),
            risk_level="LOW",
            required_permissions=("lecture_systeme",),
            timeout_seconds=8,
            read_only=True,
        )
    )

    return registry


#: Permissions connues du modèle d'outils.
#: ``reseau_lecture`` (priorité B) est dédiée à ``action_http_get`` :
#: lecture réseau externe bornée, jamais accordée par défaut.
KNOWN_PERMISSIONS = ("lecture_systeme", "ecriture_note", "reseau_lecture")

#: Outils d'observation (lecture seule) utilisables par une mission.
#: ``action_write_note`` et ``action_http_get`` restent volontairement hors
#: de cette liste : actions interactives avec confirmation et permission
#: dédiées.
READ_ONLY_TOOLS = (
    "status_read",
    "action_datetime",
    "action_workdir",
    "action_list_files",
    "action_read_file",
    "hardware_status",
    "list_sensors",
    "read_distance",
    "read_motion",
    "read_button",
    "actuator_status",
    "sensor_history",
    "roomba_list",
    "roomba_state",
)

#: Taille de lecture par défaut (octets).
DEFAULT_READ_BYTES = DEFAULT_MAX_READ_BYTES
