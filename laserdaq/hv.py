"""CAEN DT5519EN high-voltage supply: monitor every point, change voltage only if allowed.

Protocol (CAEN DT55xxE manual rev. 15, as used and commissioned in tct
src/tctscan/hardware/caen/): USB virtual serial port, 9600 baud 8N1, ASCII lines ending
in CR LF.
    query :  $CMD:MON,CH:0,PAR:VMON        answer: #CMD:OK,VAL:<value>
    set   :  $CMD:SET,CH:0,PAR:VSET,VAL:150 answer: #CMD:OK  (firmware 1.14 omits VAL)

Safety rules (tct docs/caen_dt55xxe.md):
* Never switch a channel ON from software (still an open question for this project).
* Voltage changes need ``allow_change=True``, the channel already ON, and VSET <= max.
* Every point: abort if IMON is above the software limit or any alarm bit is set.
* ``ramp_down_and_off()``: VSET 0, wait for VMON near 0, then OFF, then check.
The CAEN port is exclusive: close the CAEN control-panel notebook before a run.
"""

import time

# Channel STAT bits (manual rev. 15, copied from tct status.py). Bits 0-2 are normal.
STAT_ON, STAT_RAMP_UP, STAT_RAMP_DOWN = 0x1, 0x2, 0x4
STAT_BAD = 0x8 | 0x10 | 0x20 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800 | 0x1000


def parse_mask(text):
    """STAT/BDALARM masks come as decimal or 0x-hex text."""
    return int(text, 16 if text.lower().startswith("0x") else 10)


class HV:
    """Parameters: ``cfg`` = the [hv] table of lab.toml. ``port`` only for tests."""

    def __init__(self, cfg, port=None):
        self.cfg = cfg
        self.ch = int(cfg["channel"])
        if port is None:
            import serial
            port = serial.Serial(cfg["port"], baudrate=9600, bytesize=8, parity="N",
                                 stopbits=1, timeout=cfg.get("timeout_s", 2.0))
        self.port = port
        name = self._ask("$CMD:MON,PAR:BDNAME")
        if name != cfg["board_name"]:
            raise RuntimeError(f"HV board name {name!r} != {cfg['board_name']!r}")

    def _ask(self, command):
        self.port.write((command + "\r\n").encode("ascii"))
        for _ in range(32):  # skip stray lines until the #CMD answer
            line = self.port.readline().decode("ascii", "replace")
            if not line:
                raise RuntimeError(f"no answer from HV supply to {command}")
            if line.startswith("#CMD:"):
                body = line.strip()
                if body.startswith("#CMD:ERR"):
                    raise RuntimeError(f"HV supply refused {command}: {body}")
                return body.split("VAL:", 1)[1] if "VAL:" in body else ""
        raise RuntimeError(f"no #CMD answer to {command}")

    def mon(self, par):
        return self._ask(f"$CMD:MON,CH:{self.ch},PAR:{par}")

    def read(self):
        """One monitor snapshot: dict with vset_v, vmon_v, imon_ua, stat, alarm."""
        return {"vset_v": float(self.mon("VSET")), "vmon_v": float(self.mon("VMON")),
                "imon_ua": float(self.mon("IMON")), "stat": parse_mask(self.mon("STAT")),
                "alarm": parse_mask(self._ask("$CMD:MON,PAR:BDALARM"))}

    def check(self, snapshot, expect_on=True):
        """Return a list of problems (empty = fine) for one snapshot.

        With ``expect_on`` the channel must be ON and VMON must equal VSET (no trip,
        nobody switched it off by hand, no drift).
        """
        problems = []
        if expect_on and not snapshot["stat"] & STAT_ON:
            problems.append("HV channel is OFF")
        if expect_on and abs(abs(snapshot["vmon_v"]) - snapshot["vset_v"]) > \
                self.cfg["voltage_tolerance_v"]:
            problems.append(f"VMON {snapshot['vmon_v']} V differs from VSET {snapshot['vset_v']} V")
        if snapshot["imon_ua"] > self.cfg["imon_abort_ua"]:
            problems.append(f"IMON {snapshot['imon_ua']} uA > limit {self.cfg['imon_abort_ua']}")
        if snapshot["stat"] & STAT_BAD:
            problems.append(f"HV channel status has alarm bits: {snapshot['stat']:#x}")
        if snapshot["alarm"]:
            problems.append(f"HV board alarm: {snapshot['alarm']:#x}")
        return problems

    def set_voltage(self, volts, allow_change=False):
        """Change VSET of a channel that is already ON and wait until it is stable."""
        if not allow_change:
            raise PermissionError("HV change not allowed: pass allow_change=True")
        if not 0 <= volts <= self.cfg["max_voltage_v"]:
            raise ValueError(f"{volts} V outside 0..{self.cfg['max_voltage_v']} V")
        if not parse_mask(self.mon("STAT")) & STAT_ON:
            raise RuntimeError("HV channel is OFF; switch it on by hand first")
        self._ask(f"$CMD:SET,CH:{self.ch},PAR:VSET,VAL:{volts:.2f}")
        if abs(float(self.mon("VSET")) - volts) > 0.01:
            raise RuntimeError(f"HV supply did not accept VSET {volts}")
        return self.wait_stable(volts)

    def wait_stable(self, volts, abort_on_problems=True):
        """Wait until ramping stops and |VMON - VSET| < tolerance; check alarms each second."""
        deadline = time.time() + self.cfg["ramp_timeout_s"]
        while time.time() < deadline:
            snap = self.read()
            problems = self.check(snap, expect_on=False)
            if problems and abort_on_problems:
                raise RuntimeError("; ".join(problems))
            ramping = snap["stat"] & (STAT_RAMP_UP | STAT_RAMP_DOWN)
            if not ramping and abs(abs(snap["vmon_v"]) - volts) < self.cfg["voltage_tolerance_v"]:
                time.sleep(self.cfg["settle_s"])  # let the current settle
                return self.read()
            time.sleep(1.0)
        raise RuntimeError(f"HV did not reach {volts} V within {self.cfg['ramp_timeout_s']} s")

    def ramp_down_and_off(self):
        """Ordered shutdown: VSET 0, wait, OFF, confirm. Used on any abort."""
        try:
            self._ask(f"$CMD:SET,CH:{self.ch},PAR:VSET,VAL:0.00")
            self.wait_stable(0.0, abort_on_problems=False)  # an alarm must not stop the shutdown
        finally:
            self._ask(f"$CMD:SET,CH:{self.ch},PAR:OFF")
        time.sleep(2.0)  # the status right after OFF can still be changing
        if parse_mask(self.mon("STAT")) & STAT_ON:
            raise RuntimeError("HV channel still reports ON after OFF")

    def close(self):
        self.port.close()
