"""
Fake ACC data source for testing without the game (python main.py --demo).
Drives a simple made up track with some random variation every lap.
"""
import math
import random

from core.accReader import AccSnapshot, STATUS_LIVE

TRACK_LENGTH_M = 5200.0
V_MAX = 272.0 / 3.6
BRAKE_DECEL = 13.0   # m/s^2
ACCEL = 6.5          # m/s^2

# (position on track 0..1, apex speed km/h)
CORNERS = [
    (0.06, 85), (0.16, 140), (0.28, 105), (0.37, 190),
    (0.49, 70), (0.61, 160), (0.72, 120), (0.84, 95), (0.93, 175),
]

GEAR_TOPS = [0, 85, 120, 155, 190, 225, 255, 300]  # km/h top speed per gear


class Simulator:
    def __init__(self, track="demo_ring", car="demo_gt3", seed=None):
        self.rng = random.Random(seed)
        self.track = track
        self.car = car
        self.pos_m = TRACK_LENGTH_M * 0.995
        self.v = 150 / 3.6
        self.lap_time = 0.0
        self.completed = 0
        self.last_ms = 0
        self.best_ms = 0
        self.valid = True
        self.fuel = 60.0
        self.tyre_temp = [72.0] * 4
        self._new_lap_variation()
        self._prev_v = self.v
        self.traffic_until = 0.0

    def _new_lap_variation(self):
        self.corner_speeds = [
            (p, v * self.rng.uniform(0.96, 1.035) / 3.6) for p, v in CORNERS
        ]
        # small chance of a mistake that invalidates the lap
        self.cut_at = self.rng.random() if self.rng.random() < 0.15 else None
        self.traffic_from = self.rng.random() if self.rng.random() < 0.3 else None

    def _target_speed(self, x_m: float) -> float:
        v = V_MAX
        for p, vc in self.corner_speeds:
            d = (p * TRACK_LENGTH_M - x_m) % TRACK_LENGTH_M  # distance until the corner
            v = min(v, math.sqrt(vc * vc + 2 * BRAKE_DECEL * d))
            d_after = (x_m - p * TRACK_LENGTH_M) % TRACK_LENGTH_M
            v = min(v, math.sqrt(vc * vc + 2 * ACCEL * d_after))
        return v

    def step(self, dt: float) -> AccSnapshot:
        target = self._target_speed(self.pos_m)
        self._prev_v = self.v
        self.v = target
        self.pos_m += self.v * dt
        self.lap_time += dt
        self.fuel -= 2.9 * self.v * dt / TRACK_LENGTH_M

        if self.pos_m >= TRACK_LENGTH_M:
            self.pos_m -= TRACK_LENGTH_M
            if self.lap_time > 30:
                self.completed += 1
                self.last_ms = int(self.lap_time * 1000)
                if self.valid and (self.best_ms == 0 or self.last_ms < self.best_ms):
                    self.best_ms = self.last_ms
            self.lap_time = 0.0
            self.valid = True
            self._new_lap_variation()

        norm = self.pos_m / TRACK_LENGTH_M
        if self.cut_at is not None and norm >= self.cut_at:
            self.valid = False

        accel = (self.v - self._prev_v) / dt if dt > 0 else 0
        if accel > 0.5:
            gas, brake = 1.0, 0.0
        elif accel < -1.0:
            gas, brake = 0.0, min(1.0, -accel / BRAKE_DECEL)
        else:
            gas, brake = 0.55, 0.0

        kmh = self.v * 3.6
        gear = next(i for i in range(1, len(GEAR_TOPS)) if kmh <= GEAR_TOPS[i] or i == len(GEAR_TOPS) - 1)
        low = GEAR_TOPS[gear - 1] * 0.75
        rpm = int(4500 + (kmh - low) / max(GEAR_TOPS[gear] - low, 1) * 4000)

        for i in range(4):
            self.tyre_temp[i] += (82 + brake * 6 + (2 if i < 2 else 0) - self.tyre_temp[i]) * 0.01

        steer = 0.0
        for i, (p, _) in enumerate(self.corner_speeds):
            d = (norm - p) * TRACK_LENGTH_M
            if abs(d) < 60:
                direction = 1 if i % 2 else -1
                steer = (1 - abs(d) / 60) * 0.6 * direction

        nearest = None
        if self.traffic_from is not None and self.traffic_from <= norm <= self.traffic_from + 0.25:
            nearest = self.rng.uniform(8, 22)

        delta = int((self.lap_time * 1000) - (self.best_ms * norm)) if self.best_ms else 0

        return AccSnapshot(
            status=STATUS_LIVE,
            session_type=0,
            track=self.track,
            car=self.car,
            player="Demo Driver",
            sector_count=3,
            max_rpm=9000,
            max_fuel=120,
            completed_laps=self.completed,
            position=1,
            current_time_ms=int(self.lap_time * 1000),
            last_time_ms=self.last_ms,
            best_time_ms=self.best_ms,
            delta_ms=delta,
            current_sector=min(int(norm * 3), 2),
            is_valid_lap=self.valid,
            normalized_pos=norm,
            session_time_left=3600,
            speed_kmh=kmh,
            gas=gas,
            brake=brake,
            gear=gear + 1,
            rpm=rpm,
            steer=steer,
            fuel=self.fuel,
            fuel_per_lap=2.9,
            fuel_laps_left=self.fuel / 2.9,
            tc=3, abs=2, engine_map=1, brake_bias=56.5,
            tyre_temp=[round(t, 1) for t in self.tyre_temp],
            tyre_pressure=[27.4 + 0.02 * (t - 75) for t in self.tyre_temp],
            brake_temp=[300 + brake * 300] * 4,
            tyre_compound="dry_compound",
            air_temp=22.0,
            road_temp=29.0,
            nearest_car_m=nearest,
        )
