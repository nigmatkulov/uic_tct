"""NKT/Hamamatsu PILAS laser, control unit EGI-D2-40: reading, operator control, presets.

Protocol: PILAS manual (sample EU), section 3.3 and chapter 6 "RS232 Commands v1.1.AEe":
USB virtual COM port (FTDI), 19200 baud, 8 data bits, 1 stop bit, commands end with CR ("\\r").
    query:  tune?      answer: the value, one line ending in CR LF
    set:    tune=500   answer: "done"   (errors: "invalid command!", "data format error!")
    mState? answer: 15 numbers separated by spaces (decoded in MSTATE below).

Two classes, as for the HV supply:
* ``Laser``        READ ONLY. Runs use it to record the laser state and to check that the laser
                   is set as the chosen preset. It never sends a set command.
* ``LaserControl`` adds the set commands. Only for the operator's laser panel (05b), where a
                   person presses every button.
Not offered: CW mode, the controller's own store/saveX/loadX memory, trigger level/edge.
"""

import datetime
import re
import threading
import tomllib
from pathlib import Path

# mState? positions (manual chapter 6, "output string decoding"). Raw integers are kept.
MSTATE = ("interlock", "emission", "emission_cw", "trigger_source", "trigger_edge", "tune_mode",
          "frequency_fine", "tec_on", "diode_temp_ok", "trigger_level_measured", "head_temp_raw",
          "ext_frequency_hz", "frequency_hz", "tune_raw_mstate", "cw_power_raw")
TRIGGER = {0: "internal", 1: "external adjustable", 2: "external TTL"}   # ts= values
TUNE_MODE = {1: "auto", 0: "manual"}                                       # tm= values
# What a preset holds: trigger source, internal frequency [Hz], tune mode, tune [%].
# Tune: tune? answers in percent ("tune value: 95.10 %", lab PC 2026-12-18); tune= takes 0000-1000
# with 1000 = 100 % (manual), i.e. 0.1 % steps. The emission is never part of a preset.
PRESET_KEYS = ("ts", "f", "tm", "tune")
TUNE_TOLERANCE = 0.05                 # % : half of the 0.1 % step of tune=
LIMITS = {"ts": (0, 2), "tm": (0, 1), "tune": (0, 100), "ld": (0, 1),
          "f": (25, 40_000_000)}   # manual: "from f=25 for 25 Hz up to maximum frequency"; EGI-D2-40: 40 MHz


def number(text):
    """The last number in an answer line, e.g. 'tune = 500' -> 500.0 (NaN if none)."""
    found = re.findall(r"-?\d+(?:\.\d+)?", text)
    return float(found[-1]) if found else float("nan")


class Laser:
    """Read-only access. Parameters: ``cfg`` = [laser] table of lab.toml; ``port`` only for tests."""

    def __init__(self, cfg, port=None):
        self.cfg, self.lock = cfg, threading.Lock()   # the panel reads in a background thread
        self.port = port if port is not None else self._open()
        self.port.reset_input_buffer()     # drop the boot status message or old answers

    def _open(self):
        """Open the laser port EXCLUSIVELY (one program at a time, as the HV port)."""
        import serial
        try:
            return serial.Serial(self.cfg["port"], baudrate=19200, bytesize=8, parity="N", stopbits=1,
                                 timeout=self.cfg.get("timeout_s", 1.0), exclusive=True)
        except serial.SerialException as error:
            raise RuntimeError(f"cannot open the laser port {self.cfg['port']} ({error}). Is the laser "
                               "panel (05b) still connected? Press Disconnect there. Check with: fuser -v "
                               + self.cfg["port"]) from error

    def ask(self, command, lines=1):
        """Send one command, return the answer lines (without CR LF). Errors raise at once."""
        out = []
        with self.lock:
            self.port.reset_input_buffer()
            self.port.write((command + "\r").encode("ascii"))
            for _ in range(lines):
                line = self.port.readline().decode("ascii", "replace").strip()
                if not line:
                    break
                out.append(line)
        for line in out:
            if line.startswith(("invalid command", "data format error")):
                raise RuntimeError(f"laser refused {command!r}: {line}")
        if not out:
            raise RuntimeError(f"laser gave no answer to {command!r}")
        return out

    def state(self):
        """Decoded mState?: dict of the 15 raw integers (see MSTATE) plus 'tune' from tune?."""
        values = self.ask("mState?")[0].split()
        if len(values) != len(MSTATE):
            raise RuntimeError(f"mState? gave {len(values)} values, expected {len(MSTATE)}: {values}")
        st = dict(zip(MSTATE, (int(v) for v in values)))
        st["tune"] = number(self.ask("tune?")[0])        # percent
        return st

    def settings(self, st=None):
        """The preset values (ts, f, tm, tune) of the laser now."""
        st = st or self.state()
        return {"ts": st["trigger_source"], "f": st["frequency_hz"], "tm": st["tune_mode"], "tune": st["tune"]}

    def info(self):
        """Device information (version?, several lines) as one text."""
        return " | ".join(self.ask("version?", lines=20))

    def close(self):
        self.port.close()


def compare_preset(observed, preset):
    """Differences between the laser settings and a preset (empty list = the same).
    The internal frequency only matters with the internal trigger (ts = 0)."""
    keys = [k for k in PRESET_KEYS if not (k == "f" and preset["ts"] != 0)]
    return [f"{k}: laser {observed[k]} != preset {preset[k]}" for k in keys if not same(k, observed[k], preset[k])]


def same(key, a, b):
    """Equal settings (tune within TUNE_TOLERANCE %, the others exactly)."""
    return abs(float(a) - float(b)) <= TUNE_TOLERANCE if key == "tune" else int(a) == int(b)


# --- presets: configs/laser_presets.toml, one table per name -----------------------------
def load_presets(path="configs/laser_presets.toml"):
    """All presets as {name: {ts, f, tm, tune}}; {} if the file does not exist yet."""
    path = Path(path)
    return tomllib.loads(path.read_text()) if path.exists() else {}


def save_preset(name, values, path="configs/laser_presets.toml", note=""):
    """Add or replace one preset and rewrite the file (plain TOML, readable by hand)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("preset name: letters, digits, _ and - only")
    presets = load_presets(path)
    presets[name] = {k: (round(float(values[k]), 1) if k == "tune" else int(values[k])) for k in PRESET_KEYS}
    if note:
        presets[name]["note"] = note
    lines = ["# PILAS laser presets (05b laser panel). ts: 0 internal, 1 ext. adjustable, 2 ext. TTL trigger;",
             "# f: internal frequency [Hz]; tm: 1 auto, 0 manual tune; tune: percent (100 % = low amplitude).",
             "# A run uses [laser] preset of its run file, or \"default\"."]
    for key, p in presets.items():
        lines.append(f"\n[{key}]")
        lines += [f"{k} = {p[k]}" for k in PRESET_KEYS]
        if p.get("note"):
            lines.append(f'note = "{p["note"]}"')
    Path(path).write_text("\n".join(lines) + "\n")


class LaserControl(Laser):
    """Operator control: trigger source, frequency, tune mode, tune, emission ON/OFF.

    Every set command must be answered "done" and is read back; every command and its answer
    go into ``<log_dir>/<date>.log``.
    """

    def __init__(self, cfg, log_dir="output/laser_log", port=None):
        super().__init__(cfg, port=port)   # connecting only reads: the laser keeps its state
        self.log_path = Path(log_dir) / f"{datetime.date.today().isoformat()}.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log("connected")

    def _set(self, par, value):
        lo, hi = LIMITS[par]
        if not lo <= float(value) <= hi:
            raise ValueError(f"{par}={value} outside {lo}-{hi}")
        # tune= takes per mille with 4 digits (manual: 0500 = 50.0 %)
        command = f"tune={round(float(value) * 10):04d}" if par == "tune" else f"{par}={int(value)}"
        try:
            answer = self.ask(command)[0]
        except RuntimeError as error:
            self.log(f"{command} -> {error}")
            raise
        self.log(f"{command} -> {answer}")
        if answer != "done":
            raise RuntimeError(f"laser answered {answer!r} to {command!r} (expected 'done')")

    def apply(self, new):
        """Write the changed preset values (dict with keys of PRESET_KEYS); returns messages.
        Order: trigger source, frequency, tune mode, tune. Emission is not touched."""
        bad = [f"{k}={v} outside {LIMITS[k]}" for k, v in new.items()
               if k in LIMITS and not LIMITS[k][0] <= float(v) <= LIMITS[k][1]]
        bad += [f"{k} cannot be set here" for k in new if k not in PRESET_KEYS]
        if bad:
            return ["NOT written: " + "; ".join(bad)]
        old, msgs = self.settings(), []
        if "tune" in new and not same("tune", new["tune"], old["tune"]) and int(new.get("tm", old["tm"])) == 1:
            return ["NOT written: tune can only be changed in manual tune mode (tm = 0)"]
        for k in PRESET_KEYS:
            if k in new and not same(k, new[k], old[k]):
                self._set(k, new[k])
                msgs.append(f"{k}: {old[k]} -> {new[k]}")
        back = self.settings()
        wrong = [f"{k} read back {back[k]}" for k in new if k in PRESET_KEYS and not same(k, back[k], new[k])]
        return (msgs or ["nothing changed"]) + ([f"CHECK: {', '.join(wrong)}"] if wrong else [])

    def emission(self, on):
        """Laser emission ON (ld=1) or OFF (ld=0).

        The controller itself refuses emission without the interlock (manual 3.1.2). The mState?
        interlock field is NOT used to block: on our laser it reads 0 while the front ON button
        works (2026-12-18), so its meaning is not the one we assumed. The read-back tells.
        """
        self._set("ld", 1 if on else 0)
        back = self.state()["emission"]
        msg = f"emission {'ON' if on else 'OFF'} sent: read back {'ON' if back else 'OFF'}"
        if on and not back:
            msg += "  <-- laser did not start: look at the controller display (interlock plug? key switch?)"
        return [msg]

    def log(self, text):
        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        with open(self.log_path, "a") as f:
            f.write(f"{stamp} {text}\n")

