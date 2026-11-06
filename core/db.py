"""
SQLite storage for sessions and laps.
Telemetry of every lap is stored as a compressed json blob so laps
can be compared later in the dashboard.
"""
import json
import sqlite3
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "acc_tracker.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    track         TEXT NOT NULL,
    car           TEXT NOT NULL,
    session_type  INTEGER NOT NULL,
    player        TEXT
);

CREATE TABLE IF NOT EXISTS laps (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id         INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    lap_number         INTEGER NOT NULL,
    lap_time_ms        INTEGER NOT NULL,
    sectors            TEXT NOT NULL,
    valid              INTEGER NOT NULL,
    fuel_used          REAL,
    max_speed          REAL,
    avg_speed          REAL,
    tyre_temp          TEXT,
    tyre_pressure      TEXT,
    air_temp           REAL,
    road_temp          REAL,
    compound           TEXT,
    battle_pct         REAL,
    recorded_at        TEXT NOT NULL,
    telemetry          BLOB,
    kind               TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_laps_session ON laps(session_id);
"""

# Lap.kind: "" for a normal flying lap, otherwise the lap went through the pit lane
LAP_OUT = "out"      # started in the pit lane
LAP_IN = "in"        # ended in (or drove into) the pit lane
LAP_IN_OUT = "inout"  # both
LAP_KIND_LABELS = {LAP_OUT: "Izlazni", LAP_IN: "Ulazni", LAP_IN_OUT: "Izlazni/ulazni"}


@dataclass
class Session:
    id: int
    started_at: str
    track: str
    car: str
    session_type: int
    player: str
    lap_count: int = 0
    best_lap_ms: int | None = None


@dataclass
class Lap:
    id: int | None
    session_id: int
    lap_number: int
    lap_time_ms: int
    sectors: list
    valid: bool
    fuel_used: float = 0.0
    max_speed: float = 0.0
    avg_speed: float = 0.0
    tyre_temp: list = field(default_factory=lambda: [0.0] * 4)
    tyre_pressure: list = field(default_factory=lambda: [0.0] * 4)
    air_temp: float = 0.0
    road_temp: float = 0.0
    compound: str = ""
    battle_pct: float = 0.0
    recorded_at: str = ""
    # filled only when asked for, telemetry can be big
    telemetry: dict | None = None
    kind: str = ""
    # joined from sessions for convenience
    track: str = ""
    car: str = ""
    session_type: int = -1


def pack_telemetry(data: dict) -> bytes:
    return zlib.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"))


def unpack_telemetry(blob: bytes | None) -> dict | None:
    if not blob:
        return None
    return json.loads(zlib.decompress(blob).decode("utf-8"))


class Database:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        lap_cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(laps)")}
        if "kind" not in lap_cols:
            # databases made before laps had a kind
            self.conn.execute("ALTER TABLE laps ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ---------- sessions ----------

    def create_session(self, track: str, car: str, session_type: int, player: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO sessions (started_at, track, car, session_type, player) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), track, car, session_type, player),
        )
        self.conn.commit()
        return cur.lastrowid

    def sessions(self, track: str | None = None, car: str | None = None) -> list[Session]:
        sql = """
            SELECT s.*, COUNT(l.id) AS lap_count,
                   MIN(CASE WHEN l.valid = 1 THEN l.lap_time_ms END) AS best_lap_ms
            FROM sessions s
            LEFT JOIN laps l ON l.session_id = s.id
            WHERE (? IS NULL OR s.track = ?) AND (? IS NULL OR s.car = ?)
            GROUP BY s.id
            HAVING lap_count > 0
            ORDER BY s.started_at DESC
        """
        rows = self.conn.execute(sql, (track, track, car, car)).fetchall()
        return [
            Session(
                id=r["id"], started_at=r["started_at"], track=r["track"], car=r["car"],
                session_type=r["session_type"], player=r["player"] or "",
                lap_count=r["lap_count"], best_lap_ms=r["best_lap_ms"],
            )
            for r in rows
        ]

    def delete_session(self, session_id: int):
        self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.conn.commit()

    def tracks(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT DISTINCT track FROM sessions ORDER BY track")]

    def cars(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT DISTINCT car FROM sessions ORDER BY car")]

    # ---------- laps ----------

    def save_lap(self, lap: Lap) -> int:
        cur = self.conn.execute(
            """INSERT INTO laps (session_id, lap_number, lap_time_ms, sectors, valid, fuel_used,
                                 max_speed, avg_speed, tyre_temp, tyre_pressure, air_temp, road_temp,
                                 compound, battle_pct, recorded_at, telemetry, kind)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                lap.session_id, lap.lap_number, lap.lap_time_ms, json.dumps(lap.sectors),
                int(lap.valid), lap.fuel_used, lap.max_speed, lap.avg_speed,
                json.dumps(lap.tyre_temp), json.dumps(lap.tyre_pressure),
                lap.air_temp, lap.road_temp, lap.compound, lap.battle_pct,
                lap.recorded_at or datetime.now().isoformat(timespec="seconds"),
                pack_telemetry(lap.telemetry) if lap.telemetry else None,
                lap.kind,
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def _row_to_lap(self, r, with_telemetry: bool) -> Lap:
        return Lap(
            id=r["id"], session_id=r["session_id"], lap_number=r["lap_number"],
            lap_time_ms=r["lap_time_ms"], sectors=json.loads(r["sectors"]), valid=bool(r["valid"]),
            fuel_used=r["fuel_used"] or 0.0, max_speed=r["max_speed"] or 0.0,
            avg_speed=r["avg_speed"] or 0.0,
            tyre_temp=json.loads(r["tyre_temp"] or "[0,0,0,0]"),
            tyre_pressure=json.loads(r["tyre_pressure"] or "[0,0,0,0]"),
            air_temp=r["air_temp"] or 0.0, road_temp=r["road_temp"] or 0.0,
            compound=r["compound"] or "", battle_pct=r["battle_pct"] or 0.0,
            recorded_at=r["recorded_at"],
            telemetry=unpack_telemetry(r["telemetry"]) if with_telemetry else None,
            track=r["track"], car=r["car"], session_type=r["session_type"],
            kind=r["kind"] or "",
        )

    _LAP_SELECT = """
        SELECT l.*, s.track, s.car, s.session_type
        FROM laps l JOIN sessions s ON s.id = l.session_id
    """

    def laps_for_session(self, session_id: int) -> list[Lap]:
        rows = self.conn.execute(
            self._LAP_SELECT + " WHERE l.session_id = ? ORDER BY l.lap_number", (session_id,)
        ).fetchall()
        return [self._row_to_lap(r, False) for r in rows]

    def laps(self, track: str | None = None, car: str | None = None, valid_only: bool = False) -> list[Lap]:
        rows = self.conn.execute(
            self._LAP_SELECT
            + """ WHERE (? IS NULL OR s.track = ?) AND (? IS NULL OR s.car = ?)
                  AND (? = 0 OR l.valid = 1)
                  ORDER BY l.lap_time_ms""",
            (track, track, car, car, int(valid_only)),
        ).fetchall()
        return [self._row_to_lap(r, False) for r in rows]

    def lap(self, lap_id: int) -> Lap | None:
        r = self.conn.execute(self._LAP_SELECT + " WHERE l.id = ?", (lap_id,)).fetchone()
        return self._row_to_lap(r, True) if r else None

    def best_lap(self, track: str, car: str | None = None) -> Lap | None:
        r = self.conn.execute(
            self._LAP_SELECT
            + """ WHERE s.track = ? AND (? IS NULL OR s.car = ?) AND l.valid = 1
                  ORDER BY l.lap_time_ms LIMIT 1""",
            (track, car, car),
        ).fetchone()
        return self._row_to_lap(r, True) if r else None

    def personal_bests(self) -> list[Lap]:
        """Best valid lap for every track + car combination."""
        rows = self.conn.execute(
            self._LAP_SELECT
            + """ WHERE l.valid = 1 AND l.lap_time_ms = (
                      SELECT MIN(l2.lap_time_ms) FROM laps l2
                      JOIN sessions s2 ON s2.id = l2.session_id
                      WHERE l2.valid = 1 AND s2.track = s.track AND s2.car = s.car)
                  GROUP BY s.track, s.car
                  ORDER BY s.track, s.car"""
        ).fetchall()
        return [self._row_to_lap(r, False) for r in rows]
