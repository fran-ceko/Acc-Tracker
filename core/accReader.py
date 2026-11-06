"""
Reads ACC telemetry from the shared memory pages the game exposes
(Local\\acpmf_physics, Local\\acpmf_graphics, Local\\acpmf_static).
"""
import ctypes
import mmap
from dataclasses import dataclass, field
from ctypes import c_int, c_float, c_wchar

# ACC status
STATUS_OFF = 0
STATUS_REPLAY = 1
STATUS_LIVE = 2
STATUS_PAUSE = 3

SESSION_TYPES = {
    -1: "Unknown",
    0: "Practice",
    1: "Qualify",
    2: "Race",
    3: "Hotlap",
    4: "Time attack",
    5: "Drift",
    6: "Drag",
    7: "Hotstint",
    8: "Superpole",
}


class SPageFilePhysics(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("packetId", c_int),
        ("gas", c_float),
        ("brake", c_float),
        ("fuel", c_float),
        ("gear", c_int),
        ("rpms", c_int),
        ("steerAngle", c_float),
        ("speedKmh", c_float),
        ("velocity", c_float * 3),
        ("accG", c_float * 3),
        ("wheelSlip", c_float * 4),
        ("wheelLoad", c_float * 4),
        ("wheelsPressure", c_float * 4),
        ("wheelAngularSpeed", c_float * 4),
        ("tyreWear", c_float * 4),
        ("tyreDirtyLevel", c_float * 4),
        ("tyreCoreTemperature", c_float * 4),
        ("camberRAD", c_float * 4),
        ("suspensionTravel", c_float * 4),
        ("drs", c_float),
        ("tc", c_float),
        ("heading", c_float),
        ("pitch", c_float),
        ("roll", c_float),
        ("cgHeight", c_float),
        ("carDamage", c_float * 5),
        ("numberOfTyresOut", c_int),
        ("pitLimiterOn", c_int),
        ("abs", c_float),
        ("kersCharge", c_float),
        ("kersInput", c_float),
        ("autoShifterOn", c_int),
        ("rideHeight", c_float * 2),
        ("turboBoost", c_float),
        ("ballast", c_float),
        ("airDensity", c_float),
        ("airTemp", c_float),
        ("roadTemp", c_float),
        ("localAngularVel", c_float * 3),
        ("finalFF", c_float),
        ("performanceMeter", c_float),
        ("engineBrake", c_int),
        ("ersRecoveryLevel", c_int),
        ("ersPowerLevel", c_int),
        ("ersHeatCharging", c_int),
        ("ersIsCharging", c_int),
        ("kersCurrentKJ", c_float),
        ("drsAvailable", c_int),
        ("drsEnabled", c_int),
        ("brakeTemp", c_float * 4),
        ("clutch", c_float),
        ("tyreTempI", c_float * 4),
        ("tyreTempM", c_float * 4),
        ("tyreTempO", c_float * 4),
        ("isAIControlled", c_int),
        ("tyreContactPoint", (c_float * 3) * 4),
        ("tyreContactNormal", (c_float * 3) * 4),
        ("tyreContactHeading", (c_float * 3) * 4),
        ("brakeBias", c_float),
        ("localVelocity", c_float * 3),
        ("P2PActivations", c_int),
        ("P2PStatus", c_int),
        ("currentMaxRpm", c_int),
        ("mz", c_float * 4),
        ("fx", c_float * 4),
        ("fy", c_float * 4),
        ("slipRatio", c_float * 4),
        ("slipAngle", c_float * 4),
        ("tcinAction", c_int),
        ("absInAction", c_int),
        ("suspensionDamage", c_float * 4),
        ("tyreTemp", c_float * 4),
        ("waterTemp", c_float),
        ("brakePressure", c_float * 4),
        ("frontBrakeCompound", c_int),
        ("rearBrakeCompound", c_int),
        ("padLife", c_float * 4),
        ("discLife", c_float * 4),
    ]


class SPageFileGraphic(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("packetId", c_int),
        ("status", c_int),
        ("session", c_int),
        ("currentTime", c_wchar * 15),
        ("lastTime", c_wchar * 15),
        ("bestTime", c_wchar * 15),
        ("split", c_wchar * 15),
        ("completedLaps", c_int),
        ("position", c_int),
        ("iCurrentTime", c_int),
        ("iLastTime", c_int),
        ("iBestTime", c_int),
        ("sessionTimeLeft", c_float),
        ("distanceTraveled", c_float),
        ("isInPit", c_int),
        ("currentSectorIndex", c_int),
        ("lastSectorTime", c_int),
        ("numberOfLaps", c_int),
        ("tyreCompound", c_wchar * 33),
        ("replayTimeMultiplier", c_float),
        ("normalizedCarPosition", c_float),
        ("activeCars", c_int),
        ("carCoordinates", (c_float * 3) * 60),
        ("carID", c_int * 60),
        ("playerCarID", c_int),
        ("penaltyTime", c_float),
        ("flag", c_int),
        ("penalty", c_int),
        ("idealLineOn", c_int),
        ("isInPitLane", c_int),
        ("surfaceGrip", c_float),
        ("mandatoryPitDone", c_int),
        ("windSpeed", c_float),
        ("windDirection", c_float),
        ("isSetupMenuVisible", c_int),
        ("mainDisplayIndex", c_int),
        ("secondaryDisplayIndex", c_int),
        ("TC", c_int),
        ("TCCut", c_int),
        ("EngineMap", c_int),
        ("ABS", c_int),
        ("fuelXLap", c_float),
        ("rainLights", c_int),
        ("flashingLights", c_int),
        ("lightsStage", c_int),
        ("exhaustTemperature", c_float),
        ("wiperLV", c_int),
        ("DriverStintTotalTimeLeft", c_int),
        ("DriverStintTimeLeft", c_int),
        ("rainTyres", c_int),
        ("sessionIndex", c_int),
        ("usedFuel", c_float),
        ("deltaLapTime", c_wchar * 15),
        ("iDeltaLapTime", c_int),
        ("estimatedLapTime", c_wchar * 15),
        ("iEstimatedLapTime", c_int),
        ("isDeltaPositive", c_int),
        ("iSplit", c_int),
        ("isValidLap", c_int),
        ("fuelEstimatedLaps", c_float),
        ("trackStatus", c_wchar * 33),
        ("missingMandatoryPits", c_int),
        ("Clock", c_float),
    ]


class SPageFileStatic(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("smVersion", c_wchar * 15),
        ("acVersion", c_wchar * 15),
        ("numberOfSessions", c_int),
        ("numCars", c_int),
        ("carModel", c_wchar * 33),
        ("track", c_wchar * 33),
        ("playerName", c_wchar * 33),
        ("playerSurname", c_wchar * 33),
        ("playerNick", c_wchar * 33),
        ("sectorCount", c_int),
        ("maxTorque", c_float),
        ("maxPower", c_float),
        ("maxRpm", c_int),
        ("maxFuel", c_float),
    ]


@dataclass
class AccSnapshot:
    """Everything the tracker needs from one read of shared memory."""
    status: int = STATUS_OFF
    session_type: int = -1
    track: str = ""
    car: str = ""
    player: str = ""
    sector_count: int = 3
    max_rpm: int = 0
    max_fuel: float = 0.0

    # timing
    completed_laps: int = 0
    position: int = 0
    current_time_ms: int = 0
    last_time_ms: int = 0
    best_time_ms: int = 0
    delta_ms: int = 0
    estimated_lap_ms: int = 0
    current_sector: int = 0
    last_sector_ms: int = 0
    is_valid_lap: bool = True
    normalized_pos: float = 0.0
    session_time_left: float = 0.0
    in_pit: bool = False
    in_pit_lane: bool = False

    # driving
    speed_kmh: float = 0.0
    gas: float = 0.0
    brake: float = 0.0
    gear: int = 1  # 0 = R, 1 = N, 2 = 1st...
    rpm: int = 0
    steer: float = 0.0
    fuel: float = 0.0
    fuel_per_lap: float = 0.0
    fuel_laps_left: float = 0.0
    tc: int = 0
    abs: int = 0
    engine_map: int = 0
    brake_bias: float = 0.0

    # tyres FL, FR, RL, RR
    tyre_temp: list = field(default_factory=lambda: [0.0] * 4)
    tyre_pressure: list = field(default_factory=lambda: [0.0] * 4)
    brake_temp: list = field(default_factory=lambda: [0.0] * 4)
    tyre_compound: str = ""

    air_temp: float = 0.0
    road_temp: float = 0.0

    # nearest car distance in meters, None if alone on track
    nearest_car_m: float | None = None

    # world position of our car on the track map (meters), used for racing lines
    car_x: float | None = None
    car_z: float | None = None

    @property
    def is_live(self) -> bool:
        return self.status == STATUS_LIVE

    @property
    def gear_label(self) -> str:
        if self.gear <= 0:
            return "R"
        if self.gear == 1:
            return "N"
        return str(self.gear - 1)


# If the tracker starts before ACC, we are the ones creating the mapping and
# ACC will reuse it with our size. Our structs only cover the fields we read,
# so always map a page big enough for the full ACC structs.
# The mapping must be writable: if we create it read-only, ACC fails to map
# it for writing and crashes in its physics thread. We only ever read from it.
PAGE_SIZE = 4096


def _open_page(name: str):
    return mmap.mmap(-1, PAGE_SIZE, name, access=mmap.ACCESS_WRITE)


class AccReader:
    """
    Opens the three ACC shared memory pages. If the game is not running
    the pages are just empty (all zeros), so status will be STATUS_OFF.
    """

    def __init__(self):
        self._physics = None
        self._graphics = None
        self._static = None
        self._open()

    def _open(self):
        try:
            self._physics = _open_page("Local\\acpmf_physics")
            self._graphics = _open_page("Local\\acpmf_graphics")
            self._static = _open_page("Local\\acpmf_static")
        except OSError:
            # pages don't exist yet (ACC not started) - try again on next read
            self.close()

    def close(self):
        for page in (self._physics, self._graphics, self._static):
            if page is not None:
                page.close()
        self._physics = self._graphics = self._static = None

    @staticmethod
    def _read(page, struct_type):
        page.seek(0)
        return struct_type.from_buffer_copy(page.read(ctypes.sizeof(struct_type)))

    def read(self) -> AccSnapshot:
        if self._graphics is None:
            self._open()
            if self._graphics is None:
                return AccSnapshot()

        phy = self._read(self._physics, SPageFilePhysics)
        gfx = self._read(self._graphics, SPageFileGraphic)
        sta = self._read(self._static, SPageFileStatic)

        player = _player_coords(gfx)
        snap = AccSnapshot(
            status=gfx.status,
            session_type=gfx.session,
            track=sta.track,
            car=sta.carModel,
            player=f"{sta.playerName} {sta.playerSurname}".strip(),
            sector_count=sta.sectorCount or 3,
            max_rpm=sta.maxRpm,
            max_fuel=sta.maxFuel,
            completed_laps=gfx.completedLaps,
            position=gfx.position,
            current_time_ms=gfx.iCurrentTime,
            last_time_ms=gfx.iLastTime,
            best_time_ms=gfx.iBestTime,
            delta_ms=gfx.iDeltaLapTime,
            estimated_lap_ms=gfx.iEstimatedLapTime,
            current_sector=gfx.currentSectorIndex,
            last_sector_ms=gfx.lastSectorTime,
            is_valid_lap=bool(gfx.isValidLap),
            normalized_pos=gfx.normalizedCarPosition,
            session_time_left=gfx.sessionTimeLeft,
            in_pit=bool(gfx.isInPit),
            in_pit_lane=bool(gfx.isInPitLane),
            speed_kmh=phy.speedKmh,
            gas=phy.gas,
            brake=phy.brake,
            gear=phy.gear,
            rpm=phy.rpms,
            steer=phy.steerAngle,
            fuel=phy.fuel,
            fuel_per_lap=gfx.fuelXLap,
            fuel_laps_left=gfx.fuelEstimatedLaps,
            tc=gfx.TC,
            abs=gfx.ABS,
            engine_map=gfx.EngineMap,
            brake_bias=phy.brakeBias,
            tyre_temp=list(phy.tyreCoreTemperature),
            tyre_pressure=list(phy.wheelsPressure),
            brake_temp=list(phy.brakeTemp),
            tyre_compound=gfx.tyreCompound,
            air_temp=phy.airTemp,
            road_temp=phy.roadTemp,
            nearest_car_m=_nearest_car(gfx, player),
            car_x=player[0] if player else None,
            car_z=player[2] if player else None,
        )
        return snap


def _player_coords(gfx: SPageFileGraphic):
    """World position (x, y, z) of our car, None if not found."""
    cars = min(max(gfx.activeCars, 0), 60)
    for i in range(cars):
        if gfx.carID[i] == gfx.playerCarID:
            c = gfx.carCoordinates[i]
            return c[0], c[1], c[2]
    return None


def _nearest_car(gfx: SPageFileGraphic, player):
    """Distance in meters from the player to the closest other car."""
    cars = min(max(gfx.activeCars, 0), 60)
    if cars < 2 or player is None:
        return None

    best = None
    for i in range(cars):
        if gfx.carID[i] == gfx.playerCarID:
            continue
        c = gfx.carCoordinates[i]
        d = ((c[0] - player[0]) ** 2 + (c[1] - player[1]) ** 2 + (c[2] - player[2]) ** 2) ** 0.5
        if best is None or d < best:
            best = d
    return best
