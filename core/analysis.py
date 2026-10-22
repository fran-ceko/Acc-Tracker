"""
Lap comparison math - resampling telemetry on track position,
time delta between laps, theoretical best, consistency...
"""
import statistics

import numpy as np

from core.db import Lap

GRID_POINTS = 1000
CHANNELS = ("speed", "gas", "brake", "gear", "steer", "rpm")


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
