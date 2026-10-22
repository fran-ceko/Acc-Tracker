"""
Detects when we are fighting with another car (someone within a few car
lengths). Laps driven in a battle or in traffic are usually slower, so
the dashboard shows how much of each lap was spent close to other cars.
"""

# roughly 5 car lengths
BATTLE_DISTANCE_M = 25.0
# how long someone needs to stay close before we call it a battle
BATTLE_HOLD_SAMPLES = 10


class CombatDetector:
    def __init__(self, distance_m: float = BATTLE_DISTANCE_M):
        self.distance_m = distance_m
        self._close_streak = 0
        self._samples = 0
        self._battle_samples = 0

    def update(self, nearest_car_m: float | None) -> bool:
        """Feed one sample, returns True if we are currently in a battle."""
        self._samples += 1
        if nearest_car_m is not None and nearest_car_m <= self.distance_m:
            self._close_streak += 1
        else:
            self._close_streak = 0

        in_battle = self._close_streak >= BATTLE_HOLD_SAMPLES
        if in_battle:
            self._battle_samples += 1
        return in_battle

    @property
    def in_battle(self) -> bool:
        return self._close_streak >= BATTLE_HOLD_SAMPLES

    def lap_battle_pct(self) -> float:
        """Percentage of the current lap spent in a battle."""
        if self._samples == 0:
            return 0.0
        return 100.0 * self._battle_samples / self._samples

    def reset_lap(self):
        self._samples = 0
        self._battle_samples = 0
