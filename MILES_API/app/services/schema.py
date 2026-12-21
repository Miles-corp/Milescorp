"""Shared SQLite schema for MILES_API."""

SCHEMA_VERSION = 2

DDL = [
    'CREATE TABLE IF NOT EXISTS system_events (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    timestamp TEXT NOT NULL,\n    event_type TEXT NOT NULL,\n    message TEXT NOT NULL,\n    details TEXT\n)',
    'CREATE TABLE IF NOT EXISTS esp32_state_changes (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    timestamp TEXT NOT NULL,\n    previous_state TEXT NOT NULL,\n    new_state TEXT NOT NULL,\n    details TEXT\n)',
    'CREATE TABLE IF NOT EXISTS communication_errors (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    timestamp TEXT NOT NULL,\n    route TEXT NOT NULL,\n    error_type TEXT NOT NULL,\n    message TEXT NOT NULL\n)',
    "CREATE TABLE IF NOT EXISTS sensor_readings (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    timestamp TEXT NOT NULL,\n    sensor_id TEXT NOT NULL,\n    value REAL NOT NULL,\n    unit TEXT NOT NULL,\n    metadata_json TEXT,\n    data_origin TEXT NOT NULL DEFAULT 'unknown',\n    data_validity TEXT NOT NULL DEFAULT 'unavailable',\n    FOREIGN KEY (sensor_id) REFERENCES sensor_config(sensor_id)\n)",
    'CREATE INDEX IF NOT EXISTS idx_sensor_readings_sensor_id \nON sensor_readings(sensor_id)',
    'CREATE INDEX IF NOT EXISTS idx_sensor_readings_timestamp \nON sensor_readings(timestamp)',
    'CREATE INDEX IF NOT EXISTS idx_sensor_readings_origin \nON sensor_readings(data_origin)',
    'CREATE INDEX IF NOT EXISTS idx_sensor_readings_validity \nON sensor_readings(data_validity)',
    "CREATE TABLE IF NOT EXISTS sensor_config (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    sensor_id TEXT UNIQUE NOT NULL,\n    location TEXT,\n    unit TEXT NOT NULL,\n    is_active BOOLEAN DEFAULT 1,\n    schema_version TEXT DEFAULT 'v1.1',\n    created_at TEXT DEFAULT (datetime('now')),\n    updated_at TEXT DEFAULT (datetime('now'))\n)",
    "CREATE TABLE IF NOT EXISTS sensor_health (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    sensor_id TEXT UNIQUE NOT NULL,\n    online BOOLEAN DEFAULT 1,\n    last_seen TEXT NOT NULL,\n    rssi INTEGER,\n    consecutive_failures INTEGER DEFAULT 0,\n    data_origin TEXT NOT NULL DEFAULT 'unknown',\n    data_validity TEXT NOT NULL DEFAULT 'unavailable',\n    updated_at TEXT DEFAULT (datetime('now'))\n)",
]


REQUIRED_COLUMNS = {
    "system_events": {
        "id", "timestamp", "event_type",
        "message", "details"
    },
    "esp32_state_changes": {
        "id", "timestamp", "previous_state",
        "new_state", "details"
    },
    "communication_errors": {
        "id", "timestamp", "route",
        "error_type", "message"
    },
    "sensor_readings": {
        "id", "timestamp", "sensor_id", "value",
        "unit", "metadata_json", "data_origin",
        "data_validity"
    },
    "sensor_config": {
        "id", "sensor_id", "location", "unit",
        "is_active", "schema_version",
        "created_at", "updated_at"
    },
    "sensor_health": {
        "id", "sensor_id", "online", "last_seen",
        "rssi", "consecutive_failures", "data_origin",
        "data_validity", "updated_at"
    }
}


def _validate_existing(conn, version):
    """Only known MILES schemas may be upgraded in place on the persistent volume."""
    from app.services.esp_store import DDL as extra

    def canonical(sql):
        return " ".join(sql.replace("IF NOT EXISTS ", "").split())

    expected = {canonical(sql) for sql in (*DDL, *extra)}
    names = set()
    for name, sql in conn.execute(
        "SELECT name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"
    ):
        if not sql or canonical(sql) not in expected:
            raise RuntimeError("Unrecognised persistent schema")
        names.add(name)
    if version >= 2 and not REQUIRED_COLUMNS.keys() <= names:
        raise RuntimeError("Incomplete base schema")
    # Earlier v3 installations may lack the additive esp_motion table.
    if version == 3 and not {"esp_boot", "esp_event", "esp_publication"} <= names:
        raise RuntimeError("Incomplete connector schema")


def initialize_schema(conn, *, connector=False, strict=False):

    if conn.in_transaction:
        raise RuntimeError("Unexpected active transaction")

    conn.execute("PRAGMA foreign_keys = ON")

    with conn:
        conn.execute("BEGIN IMMEDIATE")

        version = conn.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if strict:
            _validate_existing(conn, version)
        if not 0 <= version <= 3:
            raise RuntimeError(
                f"Unsupported newer schema: {version}"
            )

        for statement in DDL:
            conn.execute(statement)

        for table, expected in REQUIRED_COLUMNS.items():
            actual = {
                row[1]
                for row in conn.execute(
                    f"PRAGMA table_info({table})"
                )
            }

            missing = expected - actual

            if missing:
                raise RuntimeError(
                    f"Invalid schema {table}: {missing}"
                )

        # Keep v2 by default. Never downgrade an already migrated database.
        target = 3 if connector or version == 3 else SCHEMA_VERSION
        if target == 3:
            from app.services.esp_store import DDL as extra
            for statement in extra:
                conn.execute(statement)
            for table, columns in (
                ("esp_motion", "publication changed_at_ms"),
                ("esp_boot", "id device_id boot_id firmware uptime_ms"),
                ("esp_publication", "id boot sensor_id epoch sequence sampled_at_ms uptime_ms age_ms received_utc acquired_estimate_utc validity value unit range_status error data_origin"),
                ("esp_event", "id boot sensor_id state error received_utc uptime_ms sequence sampled_at_ms age_ms range_status")
            ):
                if [row[1] for row in conn.execute(f"PRAGMA table_info({table})")] != columns.split():
                    raise RuntimeError(f"Invalid connector table: {table}")

            motion = list(conn.execute("PRAGMA table_info(esp_motion)"))
            links = list(conn.execute("PRAGMA foreign_key_list(esp_motion)"))
            if ([(r[2], r[5]) for r in motion] != [("INTEGER", 1), ("INTEGER", 0)]
                    or not any(tuple(r[2:5]) == ("esp_publication", "publication", "id")
                               for r in links)):
                raise RuntimeError("Invalid esp_motion identity")

            for table, key in (
                ("esp_boot", ["device_id", "boot_id"]),
                ("esp_publication", ["boot", "sensor_id", "epoch", "sequence"]),
            ):
                keys = [
                    [c[2] for c in conn.execute("SELECT * FROM pragma_index_info(?)", (idx[1],))]
                    for idx in conn.execute(f"PRAGMA index_list({table})")
                    if idx[2] and not idx[4]
                ]
                if key not in keys:
                    raise RuntimeError(f"Missing publication identity in {table}")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"SQLite integrity failure: {integrity}"
            )

        if conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchone() is not None:
            raise RuntimeError("Foreign key violations")

        conn.execute(
            f"PRAGMA user_version = {target}"
        )
