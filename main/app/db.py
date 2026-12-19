"""TruckMind v6 — Centralized SQLite connection management & query helpers."""
import sqlite3
from pathlib import Path
from typing import Any, Iterable, List, Optional
from flask import current_app, g


def connect_sqlite(db_path: Path | str) -> sqlite3.Connection:
    """Create a configured SQLite connection with foreign keys and WAL mode."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    """Get request-scoped SQLite connection."""
    if "db" not in g:
        g.db = connect_sqlite(current_app.config["DB_PATH"])
    return g.db


def close_db(exc: Optional[BaseException] = None) -> None:
    """Close request-scoped SQLite connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_all(sql: str, params: Iterable[Any] = ()) -> List[dict]:
    """Execute a parameterized SELECT and return list of dicts."""
    cur = get_db().execute(sql, tuple(params))
    return [dict(r) for r in cur.fetchall()]


def query_one(sql: str, params: Iterable[Any] = ()) -> Optional[dict]:
    """Execute a parameterized SELECT and return one dict or None."""
    cur = get_db().execute(sql, tuple(params))
    row = cur.fetchone()
    return dict(row) if row is not None else None


def execute_write(sql: str, params: Iterable[Any] = ()) -> int:
    """Execute a parameterized write inside the request DB and return lastrowid."""
    db = get_db()
    cur = db.execute(sql, tuple(params))
    db.commit()
    return cur.lastrowid


LIVE_MISSION_COLUMNS = {
    "scenario_id": "ALTER TABLE missions ADD COLUMN scenario_id TEXT",
    "progress_percent": "ALTER TABLE missions ADD COLUMN progress_percent REAL NOT NULL DEFAULT 0",
    "distance_parcourue_km": "ALTER TABLE missions ADD COLUMN distance_parcourue_km REAL NOT NULL DEFAULT 0",
    "current_lat": "ALTER TABLE missions ADD COLUMN current_lat REAL",
    "current_lon": "ALTER TABLE missions ADD COLUMN current_lon REAL",
    "current_speed_kmh": "ALTER TABLE missions ADD COLUMN current_speed_kmh REAL NOT NULL DEFAULT 0",
    "remaining_eta_h": "ALTER TABLE missions ADD COLUMN remaining_eta_h REAL",
    "sensors_json": "ALTER TABLE missions ADD COLUMN sensors_json TEXT",
    "last_telemetry_at": "ALTER TABLE missions ADD COLUMN last_telemetry_at TEXT",
}


def ensure_mission_live_columns(conn: sqlite3.Connection) -> None:
    """Add live telemetry columns to pre-existing v6 databases without rebuilding them."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(missions)").fetchall()}
    for column, ddl in LIVE_MISSION_COLUMNS.items():
        if column not in existing:
            conn.execute(ddl)
    conn.commit()


def init_app(app) -> None:
    """Register teardown handler on Flask app."""
    app.teardown_appcontext(close_db)
