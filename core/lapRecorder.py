"""
Turns the stream of snapshots into finished laps and saves them to the db.
Also keeps the live state the HUD needs (delta to personal best etc).
"""
import bisect
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from core.accReader import AccSnapshot, STATUS_LIVE
from core.combatDetector import CombatDetector
from core.db import LAP_IN, LAP_IN_OUT, LAP_OUT, Database, Lap

TELEMETRY_KEYS = ("pos", "t", "speed", "gas", "brake", "gear", "steer", "rpm", "x", "z")

# if we start recording later than this on track, the lap is not complete
MAX_START_POS = 0.03
# how many ticks we wait for ACC to update iLastTime after a lap is completed
LAST_TIME_WAIT_TICKS = 15


def _empty_telemetry() -> dict:
    return {k: [] for k in TELEMETRY_KEYS}


@dataclass
class _LapInProgress:
    start_pos: float
    start_fuel: float
    sector_marks: list = field(default_factory=list)  # cumulative ms at each sector end
    last_sector: int = 0
    valid: bool = True
    used_pit_lane: bool = False
    out_lap: bool = False      # started in the pit lane
    in_lap: bool = False       # drove into the pit lane during the lap
    left_pit_lane: bool = False
    telemetry: dict = field(default_factory=_empty_telemetry)
    tyre_temp_sum: list = field(default_factory=lambda: [0.0] * 4)
    tyre_press_sum: list = field(default_factory=lambda: [0.0] * 4)
    samples: int = 0
    speed_sum: float = 0.0
    max_speed: float = 0.0
    battle_pct: float = 0.0


def _track_pos(snap: AccSnapshot) -> float:
    # right after the line the position can still read 0.99x for a moment
    if snap.normalized_pos > 0.9 and snap.current_time_ms < 5000:
        return 0.0
    return snap.normalized_pos


def _lap_kind(lap: _LapInProgress) -> str:
    if lap.out_lap and lap.in_lap:
        return LAP_IN_OUT
    if lap.out_lap:
        return LAP_OUT
    if lap.in_lap:
        return LAP_IN
    return ""


@dataclass
class _PendingLap:
    lap: _LapInProgress
    lap_number: int
    prev_last_time: int
    end_fuel: float
    ticks: int = 0


class LapRecorder:
    def __init__(self, db: Database, on_lap_saved: Callable[[Lap], None] | None = None):
        self.db = db
        self.on_lap_saved = on_lap_saved
        self.combat = CombatDetector()

        self._session_key = None
        self._session_id = None
        self._last_completed = None
        self._lap: _LapInProgress | None = None
        self._pending: _PendingLap | None = None
        self._last_snapshot: AccSnapshot | None = None

        # personal best for the current track + car, used for live delta
        self.pb_lap: Lap | None = None
        self._pb_pos: list = []
        self._pb_t: list = []

        self.session_best_ms: int | None = None
        self.session_best_sectors: list = []
        self.last_saved_lap: Lap | None = None

    # ---------- public live info for the HUD ----------

    @property
    def pb_time_ms(self) -> int | None:
        return self.pb_lap.lap_time_ms if self.pb_lap else None

    @property
    def pb_sectors(self) -> list:
        return self.pb_lap.sectors if self.pb_lap else []

    @property
    def current_lap_kind(self) -> str:
        return _lap_kind(self._lap) if self._lap is not None else ""

    @property
    def is_recording(self) -> bool:
        return self._lap is not None and self._lap.start_pos <= MAX_START_POS

    def current_sector_times(self) -> list:
        """Sector times already completed in the lap we are driving now."""
        if self._lap is None:
            return []
        times, prev = [], 0
        for m in self._lap.sector_marks:
            times.append(m - prev)
            prev = m
        return times

    def delta_to_pb_ms(self, snap: AccSnapshot) -> int | None:
        """Live delta against the stored personal best at the same spot on track."""
        if not self._pb_pos or self._lap is None or self._lap.start_pos > MAX_START_POS:
            return None
        pb_t = self._interp_pb(_track_pos(snap))
        if pb_t is None:
            return None
        return int(snap.current_time_ms - pb_t)

    def _interp_pb(self, pos: float):
        i = bisect.bisect_left(self._pb_pos, pos)
        if i <= 0 or i >= len(self._pb_pos):
            return None
        p0, p1 = self._pb_pos[i - 1], self._pb_pos[i]
        t0, t1 = self._pb_t[i - 1], self._pb_t[i]
        if p1 == p0:
            return t0
        return t0 + (t1 - t0) * (pos - p0) / (p1 - p0)

    # ---------- feeding ----------

    def update(self, snap: AccSnapshot):
        if snap.status != STATUS_LIVE or not snap.track:
            # paused, replay or not in game - just wait
            return

        key = (snap.track, snap.car, snap.session_type)
        if key != self._session_key or (
            self._last_completed is not None and snap.completed_laps < self._last_completed
        ):
            self._start_session(snap, key)

        self._finish_pending(snap)

        if snap.completed_laps > self._last_completed:
            self._complete_lap(snap)
            self._last_completed = snap.completed_laps

        if self._lap is None:
            self._lap = self._new_lap(snap)

        self._sample(snap)
        self._last_snapshot = snap

    def _start_session(self, snap: AccSnapshot, key):
        self._session_key = key
        self._session_id = None  # created lazily when the first lap is saved
        self._last_completed = snap.completed_laps
        self._lap = None
        self._pending = None
        self.session_best_ms = None
        self.session_best_sectors = []
        self.combat.reset_lap()
        self._load_pb(snap.track, snap.car)

    def _load_pb(self, track: str, car: str):
        self.pb_lap = self.db.best_lap(track, car)
        self._pb_pos, self._pb_t = [], []
        if self.pb_lap and self.pb_lap.telemetry:
            # keep positions strictly increasing for interpolation
            last = -1.0
            for p, t in zip(self.pb_lap.telemetry["pos"], self.pb_lap.telemetry["t"]):
                if p > last:
                    self._pb_pos.append(p)
                    self._pb_t.append(t)
                    last = p

    def _new_lap(self, snap: AccSnapshot) -> _LapInProgress:
        self.combat.reset_lap()
        return _LapInProgress(
            start_pos=_track_pos(snap),
            start_fuel=snap.fuel,
            last_sector=snap.current_sector,
            used_pit_lane=snap.in_pit_lane,
            out_lap=snap.in_pit_lane,
        )

    def _sample(self, snap: AccSnapshot):
        lap = self._lap

        if snap.current_sector != lap.last_sector:
            if snap.current_sector > lap.last_sector:
                lap.sector_marks.append(snap.current_time_ms)
            lap.last_sector = snap.current_sector

        # isValidLap can still be stale for a moment after crossing the line
        if snap.current_time_ms > 1000 and not snap.is_valid_lap:
            lap.valid = False
        if snap.in_pit_lane:
            lap.used_pit_lane = True
            if not lap.out_lap or lap.left_pit_lane:
                lap.in_lap = True
        else:
            lap.left_pit_lane = True

        tel = lap.telemetry
        tel["pos"].append(round(_track_pos(snap), 5))
        tel["t"].append(snap.current_time_ms)
        tel["speed"].append(round(snap.speed_kmh, 1))
        tel["gas"].append(round(snap.gas, 3))
        tel["brake"].append(round(snap.brake, 3))
        tel["gear"].append(snap.gear - 1)
        tel["steer"].append(round(snap.steer, 3))
        tel["rpm"].append(snap.rpm)
        # car position on the map for drawing racing lines
        tel["x"].append(round(snap.car_x, 2) if snap.car_x is not None else None)
        tel["z"].append(round(snap.car_z, 2) if snap.car_z is not None else None)

        lap.samples += 1
        lap.speed_sum += snap.speed_kmh
        lap.max_speed = max(lap.max_speed, snap.speed_kmh)
        for i in range(4):
            lap.tyre_temp_sum[i] += snap.tyre_temp[i]
            lap.tyre_press_sum[i] += snap.tyre_pressure[i]

        self.combat.update(snap.nearest_car_m)

    def _complete_lap(self, snap: AccSnapshot):
        if self._lap is not None:
            prev = self._last_snapshot.last_time_ms if self._last_snapshot else 0
            self._pending = _PendingLap(
                lap=self._lap,
                lap_number=snap.completed_laps,
                prev_last_time=prev,
                end_fuel=snap.fuel,
            )
            self._pending.lap.battle_pct = self.combat.lap_battle_pct()
        self._lap = None

    def _finish_pending(self, snap: AccSnapshot):
        p = self._pending
        if p is None:
            return
        p.ticks += 1
        if snap.last_time_ms == p.prev_last_time and p.ticks < LAST_TIME_WAIT_TICKS:
            return
        self._pending = None
        if snap.last_time_ms > 0:
            self._save(p, snap.last_time_ms, snap)

    def _save(self, p: _PendingLap, lap_time_ms: int, snap: AccSnapshot):
        lap = p.lap
        if lap.start_pos > MAX_START_POS or lap.samples < 20:
            # joined the lap halfway, nothing useful to compare
            return

        marks = [m for m in lap.sector_marks if 0 < m < lap_time_ms]
        sectors = []
        prev = 0
        for m in marks:
            sectors.append(m - prev)
            prev = m
        sectors.append(lap_time_ms - prev)

        if self._session_id is None:
            self._session_id = self.db.create_session(snap.track, snap.car, snap.session_type, snap.player)

        if any(v is None for v in lap.telemetry["x"]):
            # no position data for this lap, can't draw the line
            del lap.telemetry["x"], lap.telemetry["z"]

        n = max(lap.samples, 1)
        saved = Lap(
            id=None,
            session_id=self._session_id,
            lap_number=p.lap_number,
            lap_time_ms=lap_time_ms,
            sectors=sectors,
            valid=lap.valid and not lap.used_pit_lane,
            fuel_used=round(max(lap.start_fuel - p.end_fuel, 0.0), 2),
            max_speed=round(lap.max_speed, 1),
            avg_speed=round(lap.speed_sum / n, 1),
            tyre_temp=[round(v / n, 1) for v in lap.tyre_temp_sum],
            tyre_pressure=[round(v / n, 2) for v in lap.tyre_press_sum],
            air_temp=round(snap.air_temp, 1),
            road_temp=round(snap.road_temp, 1),
            compound=snap.tyre_compound,
            battle_pct=round(lap.battle_pct, 1),
            recorded_at=datetime.now().isoformat(timespec="seconds"),
            telemetry=lap.telemetry,
            track=snap.track,
            car=snap.car,
            session_type=snap.session_type,
            kind=_lap_kind(lap),
        )
        saved.id = self.db.save_lap(saved)
        self.last_saved_lap = saved

        if saved.valid:
            if self.session_best_ms is None or lap_time_ms < self.session_best_ms:
                self.session_best_ms = lap_time_ms
            for i, t in enumerate(sectors):
                if i >= len(self.session_best_sectors):
                    self.session_best_sectors.append(t)
                else:
                    self.session_best_sectors[i] = min(self.session_best_sectors[i], t)
            if self.pb_lap is None or lap_time_ms < self.pb_lap.lap_time_ms:
                self._load_pb(snap.track, snap.car)

        if self.on_lap_saved:
            self.on_lap_saved(saved)
