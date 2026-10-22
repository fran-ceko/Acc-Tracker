"""
Lap comparison math - resampling telemetry on track position,
time delta between laps, theoretical best, consistency...
"""
import statistics
from dataclasses import dataclass

import numpy as np

from core.db import Lap

GRID_POINTS = 2000
CHANNELS = ("speed", "gas", "brake", "gear", "steer", "rpm", "x", "z")


def resample(telemetry: dict, points: int = GRID_POINTS) -> dict:
    """Put a lap's telemetry on an even 0..1 track position grid."""
    pos = np.asarray(telemetry["pos"], dtype=float)
    t = np.asarray(telemetry["t"], dtype=float)

    # interpolation needs increasing positions, drop samples going backwards
    keep = np.concatenate(([True], np.diff(pos) > 0))
    keep &= pos <= 1.0
    pos = pos[keep]

    grid = np.linspace(0.0, 1.0, points)
    out = {"pos": grid, "t": np.interp(grid, pos, t[keep])}
    for ch in CHANNELS:
        if ch in telemetry:
            out[ch] = np.interp(grid, pos, np.asarray(telemetry[ch], dtype=float)[keep])
    return out


def time_delta(lap: dict, reference: dict) -> np.ndarray:
    """Seconds lost (+) or gained (-) against the reference at every point."""
    return (lap["t"] - reference["t"]) / 1000.0


def gain_loss_zones(delta: np.ndarray, zones: int = 20) -> list[tuple[float, float, float]]:
    """
    Split the lap into equal zones and return how much time was lost in each,
    as (start pos, end pos, seconds), sorted by biggest loss first.
    """
    n = len(delta)
    edges = np.linspace(0, n - 1, zones + 1).astype(int)
    result = []
    for a, b in zip(edges[:-1], edges[1:]):
        result.append((a / (n - 1), b / (n - 1), float(delta[b] - delta[a])))
    return sorted(result, key=lambda z: -z[2])


def best_sectors(laps: list[Lap]) -> list[int]:
    best = []
    for lap in laps:
        if not lap.valid:
            continue
        for i, t in enumerate(lap.sectors):
            if i >= len(best):
                best.append(t)
            else:
                best[i] = min(best[i], t)
    return best


def theoretical_best(laps: list[Lap]) -> int | None:
    """Sum of the best sectors - the lap you could do if everything came together."""
    sectors = best_sectors(laps)
    counts = {len(l.sectors) for l in laps if l.valid}
    if not sectors or len(counts) != 1:
        return None
    return sum(sectors)


def consistency(laps: list[Lap]) -> float | None:
    """Standard deviation of valid lap times in seconds, outliers (>107%) ignored."""
    times = [l.lap_time_ms for l in laps if l.valid]
    if len(times) < 2:
        return None
    cutoff = min(times) * 1.07
    times = [t for t in times if t <= cutoff]
    if len(times) < 2:
        return None
    return statistics.stdev(times) / 1000.0


def average_lap(laps: list[Lap]) -> int | None:
    times = [l.lap_time_ms for l in laps if l.valid]
    if not times:
        return None
    return int(sum(times) / len(times))


# ---------------------------------------------------------------- racing line

def has_line(res: dict) -> bool:
    return "x" in res and "z" in res


def track_length_m(res: dict) -> float:
    """Length of the lap in meters, from the driven line or from speed if we have no positions."""
    if has_line(res):
        return float(np.hypot(np.diff(res["x"]), np.diff(res["z"])).sum())
    dt = np.diff(res["t"]) / 1000.0
    return float((res["speed"][:-1] / 3.6 * dt).sum())


def _normals(res: dict):
    dx = np.gradient(res["x"])
    dz = np.gradient(res["z"])
    length = np.hypot(dx, dz)
    length[length == 0] = 1
    # left side of the driving direction
    return -dz / length, dx / length


def line_offset(lap: dict, reference: dict) -> np.ndarray:
    """Sideways distance (m) of the lap's line from the reference line, + is to the left."""
    nx, nz = _normals(reference)
    return (lap["x"] - reference["x"]) * nx + (lap["z"] - reference["z"]) * nz


def turn_direction(reference: dict, i: int, window: int = 20) -> int:
    """+1 for a left hand corner, -1 for right, judged from the heading change around i."""
    n = len(reference["x"])
    a, b = max(i - window, 1), min(i + window, n - 2)
    h1 = np.arctan2(reference["z"][a] - reference["z"][a - 1], reference["x"][a] - reference["x"][a - 1])
    h2 = np.arctan2(reference["z"][b + 1] - reference["z"][b], reference["x"][b + 1] - reference["x"][b])
    diff = (h2 - h1 + np.pi) % (2 * np.pi) - np.pi
    return 1 if diff > 0 else -1


# ---------------------------------------------------------------- corners

@dataclass
class Corner:
    number: int
    apex: int    # index on the resampled grid
    start: int   # where braking starts on the reference
    end: int     # where full throttle is back on the reference
    min_speed: float


def find_corners(reference: dict, min_drop_kmh: float = 12.0) -> list[Corner]:
    """Corners = local minimums of speed with a decent drop before them."""
    speed = reference["speed"]
    n = len(speed)
    window = max(n // 100, 5)
    corners = []
    for i in range(window, n - window):
        seg = speed[i - window:i + window + 1]
        if speed[i] != seg.min() or (corners and i - corners[-1].apex < window * 2):
            continue
        before = speed[max(0, i - window * 8):i].max(initial=speed[i])
        if before - speed[i] < min_drop_kmh:
            continue
        start = i
        while start > 0 and i - start < window * 10 and (reference["brake"][start] > 0.05 or speed[start - 1] > speed[start]):
            start -= 1
        end = i
        while end < n - 1 and end - i < window * 10 and reference["gas"][end] < 0.95:
            end += 1
        corners.append(Corner(len(corners) + 1, i, start, end, float(speed[i])))
    return corners


@dataclass
class CornerReport:
    corner: Corner
    time_lost: float              # seconds, + means slower than the reference
    min_speed_diff: float         # km/h, + means faster at the apex
    brake_diff_m: float | None    # + means braking later
    throttle_diff_m: float | None  # + means full throttle later
    apex_offset_m: float | None   # + means further from the inside at the apex
    entry_offset_m: float | None  # + means further to the outside on entry

    def tips(self) -> list[str]:
        """Plain language hints, most important first."""
        tips = []
        if self.brake_diff_m is not None and self.brake_diff_m < -6:
            tips.append(f"kočiš {abs(self.brake_diff_m):.0f} m ranije")
        elif self.brake_diff_m is not None and self.brake_diff_m > 6 and self.min_speed_diff < -2:
            tips.append(f"kočiš {self.brake_diff_m:.0f} m kasnije pa ne stigneš usporiti – prebrzo na ulazu")
        if self.min_speed_diff < -2:
            tips.append(f"{abs(self.min_speed_diff):.0f} km/h sporije kroz apeks")
        if self.apex_offset_m is not None and self.apex_offset_m > 1.0:
            tips.append(f"promašen apeks za {self.apex_offset_m:.1f} m – drži se bliže unutarnjoj strani")
        if self.entry_offset_m is not None and self.entry_offset_m < -1.5:
            tips.append(f"na ulazu {abs(self.entry_offset_m):.1f} m preuzak – iskoristi širinu staze")
        if self.throttle_diff_m is not None and self.throttle_diff_m > 8:
            tips.append(f"puni gas {self.throttle_diff_m:.0f} m kasnije na izlazu")
        if not tips and self.time_lost > 0.03:
            tips.append("sitne razlike kroz cijeli zavoj")
        return tips


def _first_index(mask: np.ndarray):
    idx = np.flatnonzero(mask)
    return int(idx[0]) if len(idx) else None


def compare_corners(lap: dict, reference: dict, corners: list[Corner] | None = None) -> list[CornerReport]:
    corners = corners if corners is not None else find_corners(reference)
    meters_per_point = track_length_m(reference) / (len(reference["pos"]) - 1)
    line = has_line(lap) and has_line(reference)
    offset = line_offset(lap, reference) if line else None
    delta = time_delta(lap, reference)
    reports = []

    for c in corners:
        a = max(c.start - 10, 0)
        b = min(c.end + 10, len(delta) - 1)
        time_lost = float(delta[b] - delta[a])

        # braking point - first real brake input in the approach
        search = slice(max(c.start - 60, 0), c.apex + 1)
        rb = _first_index(reference["brake"][search] > 0.2)
        lb = _first_index(lap["brake"][search] > 0.2)
        brake_diff = (lb - rb) * meters_per_point if rb is not None and lb is not None else None

        # back on full throttle after the apex
        exit_ = slice(c.apex, min(c.apex + (c.end - c.apex) * 3 + 40, len(delta)))
        rt = _first_index(reference["gas"][exit_] > 0.95)
        lt = _first_index(lap["gas"][exit_] > 0.95)
        throttle_diff = (lt - rt) * meters_per_point if rt is not None and lt is not None else None

        apex_off = entry_off = None
        if line:
            direction = turn_direction(reference, c.apex)
            # positive = further away from the inside than the reference
            apex_off = float(-offset[c.apex] * direction)
            entry_off = float(-offset[c.start] * direction)

        reports.append(CornerReport(
            corner=c,
            time_lost=time_lost,
            min_speed_diff=float(lap["speed"][a:b + 1].min() - reference["speed"][a:b + 1].min()),
            brake_diff_m=brake_diff,
            throttle_diff_m=throttle_diff,
            apex_offset_m=apex_off,
            entry_offset_m=entry_off,
        ))
    return reports
