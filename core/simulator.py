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
HALF_WIDTH_M = 6.0   # half of the track width

# made up tracks: (position on track 0..1, apex speed km/h, turn angle in degrees)
# angles of each track add up to 360 so the track closes
TRACK_LAYOUTS = {
    "demo_ring": [
        (0.06, 85, 110), (0.16, 140, -40), (0.28, 105, 90), (0.37, 190, 25),
        (0.49, 70, 150), (0.61, 160, -35), (0.72, 120, 60), (0.84, 95, 80), (0.93, 175, -80),
    ],
    "demo_park": [
        (0.05, 75, 95), (0.14, 120, 70), (0.25, 180, -30), (0.33, 95, 110),
        (0.45, 150, -60), (0.55, 65, 120), (0.68, 135, -45), (0.79, 100, 90), (0.9, 160, 10),
    ],
}

GEAR_TOPS = [0, 85, 120, 155, 190, 225, 255, 300]  # km/h top speed per gear


def _build_centerline(corners, points: int = 2600):
    """Integrate the turn angles into an x/z centerline of the track."""
    ds = TRACK_LENGTH_M / points
    heading, x, z = 0.0, 0.0, 0.0
    xs, zs, hs, ks = [], [], [], []
    for i in range(points):
        s_m = i * ds
        k = 0.0
        for p, apex_kmh, angle in corners:
            sigma = 18 + apex_kmh * 0.22
            d = (s_m - p * TRACK_LENGTH_M + TRACK_LENGTH_M / 2) % TRACK_LENGTH_M - TRACK_LENGTH_M / 2
            k += math.radians(angle) * math.exp(-0.5 * (d / sigma) ** 2) / (sigma * math.sqrt(2 * math.pi))
        xs.append(x)
        zs.append(z)
        hs.append(heading)
        ks.append(k)
        heading += k * ds
        x += math.cos(heading) * ds
        z += math.sin(heading) * ds
    # spread the small closing error over the whole lap
    for i in range(points):
        xs[i] -= x * i / points
        zs[i] -= z * i / points
    return xs, zs, hs, ks


class Simulator:
    def __init__(self, track=None, car="demo_gt3", seed=None):
        self.rng = random.Random(seed)
        self.track = track or self.rng.choice(list(TRACK_LAYOUTS))
        self.corners = TRACK_LAYOUTS.get(self.track, TRACK_LAYOUTS["demo_ring"])
        self.car = car
        self._cx, self._cz, self._heading, self._curv = _build_centerline(self.corners)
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

    def _new_lap_variation(self):
        # how the driver takes every corner this lap:
        # depth = how close to the apex (1 = perfect), shift = early (-) / late (+) apex in meters
        self.lines = []
        self.corner_speeds = []
        for p, v, _angle in self.corners:
            depth = self.rng.uniform(0.55, 1.05)
            shift = self.rng.gauss(0, 8)
            self.lines.append((depth, shift))
            quality = 0.965 + 0.06 * (depth - 0.55) / 0.5 - 0.0015 * abs(shift) + self.rng.uniform(-0.01, 0.01)
            self.corner_speeds.append((p, v * quality / 3.6))
        # small chance of a mistake that invalidates the lap
        self.cut_at = self.rng.random() if self.rng.random() < 0.15 else None
        self.traffic_from = self.rng.random() if self.rng.random() < 0.3 else None

    def _line_offset(self, s_m: float) -> float:
        """Sideways distance from the centerline, + is to the left."""
        offset = 0.0
        for (p, _v, angle), (depth, shift) in zip(self.corners, self.lines):
            d = (s_m - p * TRACK_LENGTH_M - shift + TRACK_LENGTH_M / 2) % TRACK_LENGTH_M - TRACK_LENGTH_M / 2
            w = 45.0
            shape = (1 + depth) * math.exp(-(d / w) ** 2) - 1   # inside at the apex, outside around it
            offset += math.copysign(1, angle) * HALF_WIDTH_M * 0.85 * shape * math.exp(-(d / (2.5 * w)) ** 2)
        return max(-HALF_WIDTH_M, min(HALF_WIDTH_M, offset))

    def _world_pos(self, s_m: float):
        n = len(self._cx)
        f = (s_m / TRACK_LENGTH_M % 1.0) * n
        i = int(f) % n
        j = (i + 1) % n
        t = f - int(f)
        x = self._cx[i] + (self._cx[j] - self._cx[i]) * t
        z = self._cz[i] + (self._cz[j] - self._cz[i]) * t
        h = self._heading[i]
        off = self._line_offset(s_m)
        return x - math.sin(h) * off, z + math.cos(h) * off, self._curv[i]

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

        car_x, car_z, curvature = self._world_pos(self.pos_m)
        steer = max(-1.0, min(1.0, curvature * 40))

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
            car_x=car_x,
            car_z=car_z,
        )
