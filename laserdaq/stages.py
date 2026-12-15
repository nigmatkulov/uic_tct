"""Three Zaber X-LSM200A stages (X, Y, Z) with the safety rules of the tct project.

Safety rules (from tct docs/motion_safety.md and docs/coordinate_system.md):
* Stages are found by SERIAL NUMBER, never by address or order.
* The code never homes. Every axis must already report "homed".
* Every target is checked against the machine limits (0-200 mm) AND the smaller
  operational limits of the installed setup BEFORE anything moves.
* Machine Z increases DOWNWARD, toward the sensor. To stay clear of the sensor:
  when Z goes up (smaller Z) move Z first; when Z goes down (larger Z) move Z last.
* After each move: wait the settle time, read all three positions back and refuse to
  continue if any differs from its target by more than the tolerance.
* Backlash: X and Y are always approached from the same side (from smaller values) by
  first going to ``target - overshoot``. The readback is the motor step count, not a
  measurement of the true position, so this is the only backlash protection we have.
* Ctrl-C or any error: ``stop()`` stops all axes. Nothing ever restarts by itself.

zaber-motion calls used (same as tct src/tctscan/hardware/zaber/stages.py):
Connection.open_serial_port, detect_devices, device.serial_number, device.get_axis(1),
axis.is_homed, axis.get_position, axis.move_absolute, axis.settings.get, axis.stop.
"""

import time

AXES = ("x", "y", "z")


class Stages:
    """Parameters: ``cfg`` = the [stages] table of lab.toml.

    ``axes`` is only for tests: a dict {"x": axis, "y": axis, "z": axis} of fake axes.
    """

    def __init__(self, cfg, axes=None):
        self.cfg = cfg
        self.connection = None
        # Optional scan region {"x": [lo, hi], "y": [lo, hi]} in mm, set from the run file by
        # scan.start_run: only the 3 read-out strips may be lit (Grigory, 2026-12-15).
        self.region = None
        if axes is None:
            axes = self._open()
        self.axes = axes
        self._check_state()

    # -- connection -------------------------------------------------------------
    def _open(self):
        from zaber_motion import Units
        from zaber_motion.ascii import Connection
        self.units = Units
        self.connection = Connection.open_serial_port(self.cfg["port"], direct=True)
        found = {str(d.serial_number): d for d in self.connection.detect_devices()}
        want = {axis: str(self.cfg["serials"][axis]) for axis in AXES}
        if sorted(found) != sorted(want.values()):
            self.connection.close()
            raise RuntimeError(f"stage serial numbers {sorted(found)} != expected {want}")
        return {axis: found[serial].get_axis(1) for axis, serial in want.items()}

    def _unit(self, kind):
        u = getattr(self, "units", None)
        if u is None:
            return None  # fake axes in tests work in mm already
        return {"mm": u.LENGTH_MILLIMETRES, "speed": u.VELOCITY_MILLIMETRES_PER_SECOND,
                "accel": u.ACCELERATION_MILLIMETRES_PER_SECOND_SQUARED}[kind]

    def _check_state(self):
        """Read-only checks after connecting: homed, speed/acceleration, position in limits."""
        for axis in AXES:
            a = self.axes[axis]
            if not a.is_homed():
                raise RuntimeError(f"{axis} stage is not homed; home it by hand in Zaber Launcher")
            speed = a.settings.get("maxspeed", self._unit("speed"))
            accel = a.settings.get("motion.accelonly", self._unit("accel"))
            decel = a.settings.get("motion.decelonly", self._unit("accel"))
            for name, got, want in (("maxspeed", speed, self.cfg["maxspeed_mm_s"][axis]),
                                    ("acceleration", accel, self.cfg["accel_mm_s2"][axis]),
                                    ("deceleration", decel, self.cfg["accel_mm_s2"][axis])):
                if abs(got - want) > 0.01 * want:
                    raise RuntimeError(f"{axis} {name} is {got}, lab.toml says {want}")
        self.check_target(self.position())

    def close(self):
        if self.connection is not None:
            self.connection.close()

    # -- positions --------------------------------------------------------------
    def position(self):
        """Read (x, y, z) in mm."""
        return tuple(float(self.axes[a].get_position(self._unit("mm"))) for a in AXES)

    def check_target(self, xyz, region=True):
        """Raise ValueError if any coordinate is outside the machine or operational limits
        (and the scan region, unless ``region=False``: used for the short approach overshoot)."""
        for axis, value in zip(AXES, xyz):
            for table in ("machine_limits_mm", "operational_limits_mm"):
                lo, hi = self.cfg[table][axis]
                if not lo <= value <= hi:
                    raise ValueError(f"{axis} = {value} mm is outside {table} [{lo}, {hi}]")
            if region and self.region and axis in self.region:
                lo, hi = self.region[axis]
                if not lo <= value <= hi:
                    raise ValueError(f"{axis} = {value} mm is outside the scan region [{lo}, {hi}] "
                                     "of the run file (the read-out strips)")

    def move_to(self, x, y, z):
        """Move safely to (x, y, z) mm. Returns the read-back position."""
        target = (float(x), float(y), float(z))
        over = float(self.cfg["approach_overshoot_mm"])
        self.check_target(target)
        # the overshoot points must also be inside the limits
        self.check_target((target[0] - over, target[1] - over, target[2]), region=False)
        z_now = self.position()[2]
        if target[2] < z_now:          # going up, away from the sensor: Z first
            self._move("z", target[2])
        for axis, value in (("x", target[0]), ("y", target[1])):
            if over > 0:
                self._move(axis, value - over)
            self._move(axis, value)
        if target[2] >= z_now:         # going down, toward the sensor: Z last
            self._move("z", target[2])
        return self._verify(target)

    def _move(self, axis, value):
        self.axes[axis].move_absolute(value, self._unit("mm"), True)  # waits until idle
        time.sleep(self.cfg["settle_s"][axis])

    def _verify(self, target):
        got = self.position()
        tol = self.cfg["position_tolerance_mm"]
        for axis, want, have in zip(AXES, target, got):
            if abs(want - have) > tol:
                raise RuntimeError(f"{axis} read back {have} mm, wanted {want} mm (tol {tol})")
        return got

    def stop(self):
        """Stop every axis now (does not wait). Use after Ctrl-C or an error."""
        for axis in AXES:
            try:
                self.axes[axis].stop(wait_until_idle=False)
            except Exception as error:  # keep trying the other axes
                print(f"could not stop {axis}: {error}")
