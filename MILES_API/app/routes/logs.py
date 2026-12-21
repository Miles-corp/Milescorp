"""Route des journaux pour l'API MILES.

Fournit GET /api/v1/logs qui retourne les événements récents
enregistrés dans la base de données SQLite.
"""

from fastapi import APIRouter, Query
from typing import Any

router = APIRouter()


@router.get(
    "/logs",
    tags=["logs"],
    summary="Événements récents",
    description="Retourne les événements récents enregistrés dans la base de données SQLite.",
)
async def get_logs(limit: int = Query(50, ge=1, le=1000)) -> list[dict[str, Any]]:
    """Retourne les événements récents de la base de données.

    Args:
        limit: Nombre maximal d'événements à retourner (1-1000).
    """
    from app.services.database import db

    try:
        conn = db._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT timestamp, event_type, message, details
            FROM system_events
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = cursor.fetchall()
        return [
            {
                "timestamp": row[0],
                "event_type": row[1],
                "message": row[2],
                "details": row[3],
            }
            for row in rows
        ]
    except Exception:
        # En cas d'erreur, retourner une liste vide avec une indication
        return [
            {
                "timestamp": "",
                "event_type": "error",
                "message": "Impossible de lire les journaux",
                "details": None,
            }
        ]