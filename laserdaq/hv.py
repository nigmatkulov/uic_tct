"""CAEN DT5519EN high-voltage supply: READ-ONLY monitor.

Protocol (CAEN DT55xxE manual rev. 15, as used and commissioned in tct
src/tctscan/hardware/caen/): USB virtual serial port, 9600 baud 8N1, ASCII lines ending
in CR LF.
    query :  $CMD:MON,CH:0,PAR:VMON        answer: #CMD:OK,VAL:<value>;

Rules (Grigory, 2026-12-14): the operator sets and switches the HV by hand; this code
sends NO set command and never ramps down by itself. It only reads (MON commands).
* Every point: the run stops if IMON is above the software limit, an alarm bit is set,
  the channel is OFF, or VMON differs from VSET.
The CAEN port is exclusive: close the CAEN control-panel notebook before a run.
"""

import time

# Channel STAT bits (manual rev. 15, copied from tct status.py). Bits 0-2 are normal.
STAT_ON, STAT_RAMP_UP, STAT_RAMP_DOWN = 0x1, 0x2, 0x4
STAT_BAD = 0x8 | 0x10 | 0x20 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800 | 0x1000


def parse_mask(text):
    """STAT/BDALARM masks come as decimal or 0x-hex text."""
    return int(text, 16 if text.lower().startswith("0x") else 10)


def parse_value(body):
    """Value of a '#CMD:OK,VAL:<value>' answer, as text.

    The real DT5519EN ends the value with ';' (seen on the lab PC: 'VAL:185.00;'; tct strips it
    the same way). A value list ('a;b;...') would mean an answer for several channels: refused,
    because we always ask for one channel.
    """
    if "VAL:" not in body:
        return ""
    value = body.split("VAL:", 1)[1].removesuffix(";")
    if ";" in value:
        raise RuntimeError(f"HV answer has several values, expected one: {body}")
    return value


class HV:
    """Parameters: ``cfg`` = the [hv] table of lab.toml. ``port`` only for tests."""

    def __init__(self, cfg, port=None):
        self.cfg = cfg
        self.ch = int(cfg["channel"])
        self.port = port if port is not None else self._open()
        self.port.reset_input_buffer()   # drop anything left from an earlier session
        name = self._ask("$CMD:MON,PAR:BDNAME")
        if name != cfg["board_name"]:
            raise RuntimeError(f"HV board name {name!r} != {cfg['board_name']!r}")

    def _open(self):
        """Open the CAEN port EXCLUSIVELY: if another program (or another notebook kernel)
        already has it open, this fails at once with a clear error instead of the two
        programs stealing each other's answers."""
        import serial
        try:
            return serial.Serial(self.cfg["port"], baudrate=9600, bytesize=8, parity="N", stopbits=1,
                                 timeout=self.cfg.get("timeout_s", 2.0), exclusive=True)
        except serial.SerialException as error:
            raise RuntimeError(f"cannot open the HV port {self.cfg['port']} ({error}). Is it open in another "
                               "notebook or program? Check with: fuser -v " + self.cfg["port"]) from error

    def _reopen(self):
        """Close and open the port again after a port error (only the real port, not a test port)."""
        if not hasattr(self.port, "port"):   # test port: nothing to reopen
            return
        try:
            self.port.close()
        except Exception:
            pass
        self.port = self._open()

    def _ask(self, command, tries=3):
        """Send one MON command and return its value (text). Retries a garbled answer.

        Before every try the input buffer is emptied, so an old, stale answer (e.g. left
        over from an interrupted session) cannot be taken as the answer to this command.
        A complete answer is one line '#CMD:OK,VAL:<value>' ending in CR LF with a value.
        '#CMD:ERR' is a real refusal: raised at once, never retried.
        """
        bad = []
        for _ in range(tries):
            line = ""
            try:
                self.port.reset_input_buffer()
                self.port.write((command + "\r\n").encode("ascii"))
                for _ in range(32):  # skip stray lines until the #CMD answer
                    line = self.port.readline().decode("ascii", "replace")
                    if not line or line.startswith("#CMD:"):
                        break
            except OSError as error:   # serial.SerialException is an OSError: port hiccup
                bad.append(f"port error: {error}")
                self._reopen()
                continue
            if line.startswith("#CMD:ERR"):
                raise RuntimeError(f"HV supply refused {command}: {line.strip()}")
            if line.startswith("#CMD:OK") and line.endswith("\r\n") and parse_value(line.strip()):
                if bad:
                    print(f"HV: {command} needed {len(bad) + 1} tries (bad answers: {bad})")
                return parse_value(line.strip())
            bad.append(line)
        raise RuntimeError(f"HV supply gave no valid answer to {command} in {tries} tries: {bad}")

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

    def wait_until_stable(self, volts):
        """READ ONLY. Wait until the operator's new voltage is reached and stable.

        The operator sets the voltage by hand (Grigory, 2026-12-14: no remote HV setting).
        This only reads: ramping finished, |VSET| and |VMON| equal ``volts`` within the
        tolerance, no alarm; then waits ``settle_s`` for the current to settle.
        """
        deadline = time.time() + self.cfg["ramp_timeout_s"]
        while time.time() < deadline:
            snap = self.read()
            if self.check(snap, expect_on=False):
                raise RuntimeError("; ".join(self.check(snap, expect_on=False)))
            ramping = snap["stat"] & (STAT_RAMP_UP | STAT_RAMP_DOWN)
            tol = self.cfg["voltage_tolerance_v"]
            if not ramping and abs(snap["vset_v"] - volts) < tol and \
                    abs(abs(snap["vmon_v"]) - volts) < tol:
                time.sleep(self.cfg["settle_s"])
                return self.read()
            time.sleep(1.0)
        raise RuntimeError(f"HV is not at {volts} V after {self.cfg['ramp_timeout_s']} s")

    def close(self):
        self.port.close()
