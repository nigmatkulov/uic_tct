"""CAEN DT5519EN: operator control (set voltage, current limit, ramps, ON/OFF).

This module is ONLY for the operator's HV panel (notebooks/05_hv_panel.ipynb), where a
person presses every button. The data-taking code never imports it: runs use the
read-only ``hv.HV`` and never change the HV (Grigory, 2026-12-14).

Protocol: CAEN DT55xxE manual rev. 15, section 5 (USB virtual serial port, 9600 8N1,
ASCII lines ending in CR LF):
    monitor: $CMD:MON,CH:<0-3>,PAR:<par>             answer #CMD:OK,VAL:<value>;
    set:     $CMD:SET,CH:<0-3>,PAR:<par>[,VAL:<v>]   answer #CMD:OK  (firmware 1.14 sends no VAL, tct)
Channels are the native CAEN numbers 0-3 (sensor on 0). The group address CH:4 is never
used (tct rule). Not offered: EEPROM format, firmware upload, zero-current detect.

Safety (what this code checks before it writes):
* VSET and ISET within the device ranges (read at connect) AND within the operator limits
  given to ``HVControl`` (``max_vset_v``, ``max_iset_ua``).
* Ramp up/down 1-100 V/s: DT5519E column of the manual's specification table.
* ON only when the board has no alarm and the channel has no alarm bit.
* Every SET is read back and compared; every SET and its answer go into a log file.
"""

import datetime
import threading
from pathlib import Path

from .hv import HV, STAT_BAD, parse_mask

# Channel STAT bits, manual rev. 15 p. 17 (same numbers as in hv.py).
STAT_NAMES = {0x1: "ON", 0x2: "RAMP UP", 0x4: "RAMP DOWN", 0x8: "OVC", 0x10: "OVV", 0x20: "UNV",
              0x40: "MAXV", 0x80: "TRIP", 0x100: "MAXPW", 0x200: "TWARN", 0x400: "OVT",
              0x800: "KILL", 0x1000: "INTLCK"}

# Ranges from the manual's specification table, DT5519E column (p. 15).
RAMP_RANGE_V_S = (1.0, 100.0)     # "Ramp Up/Down 1-100 V/s, 1 V/s step"

# The parameters the operator may set, with the text format of the value (manual p. 17-18),
# in the order of writing (as tct): current range, current limit, ramps, voltage LAST.
# Trip and power-down mode are only read (they stay as configured).
SET_FORMAT = {"IMRANGE": "{}", "ISET": "{:.2f}", "RUP": "{:.0f}", "RDW": "{:.0f}", "VSET": "{:.2f}"}
SET_ORDER = tuple(SET_FORMAT)
NUMBERS = ("ISET", "RUP", "RDW", "VSET")
RANGES = ("LOW", "HIGH")          # IMON range (manual p. 8): DT5519E LOW = 300 uA full scale, 1 nA; HIGH = 3 mA, 10 nA
SHOW_ONLY = ("TRIP", "PDWN", "POL")


def stat_text(stat):
    """'ON, RAMP UP' etc. for a STAT mask; 'OFF' when no bit is set."""
    names = [name for bit, name in STAT_NAMES.items() if stat & bit]
    return ", ".join(names) if names else "OFF"


class HVControl(HV):
    """Operator control of the 4 channels of the DT5519EN.

    Parameters: ``cfg`` = [hv] table of lab.toml; ``max_vset_v`` / ``max_iset_ua`` = operator
    limits (the panel settings); ``log_dir`` = folder of the daily command log; ``port`` only
    for tests and the fake board. Opening and closing the port does not change any output.
    """

    def __init__(self, cfg, max_vset_v, max_iset_ua, log_dir="output/hv_log", channels=(0, 1, 2, 3),
                 port=None):
        self.lock = threading.Lock()       # the panel reads in a background thread: one command at a time
        super().__init__(cfg, port=port)   # opens the port exclusively and checks the board name
        self.channels = tuple(channels)
        if not set(self.channels) <= {0, 1, 2, 3}:
            raise ValueError("channels must be native CAEN channels 0-3 (4 = group address, not allowed)")
        self.max_vset_v, self.max_iset_ua = float(max_vset_v), float(max_iset_ua)
        self.log_path = Path(log_dir) / f"{datetime.date.today().isoformat()}.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.board = {par: self._ask(f"$CMD:MON,PAR:{par}") for par in ("BDNAME", "BDSNUM", "BDFREL")}
        # Device ranges of VSET and ISET (read, not assumed), per channel.
        self.ranges = {ch: {par: float(self.mon_ch(ch, par)) for par in ("VMIN", "VMAX", "IMIN", "IMAXH", "IMAXL")}
                       for ch in self.channels}
        self.log(f"connected {self.board} channels {self.channels} limits VSET <= {self.max_vset_v} V, "
                 f"ISET <= {self.max_iset_ua} uA")

    # --- reading ------------------------------------------------------------------------
    def mon_ch(self, ch, par):
        """One monitor value (text) of channel ``ch``."""
        with self.lock:
            return self._ask(f"$CMD:MON,CH:{int(ch)},PAR:{par}")

    def board_status(self):
        """Board alarm mask and interlock state."""
        with self.lock:
            return {"alarm": parse_mask(self._ask("$CMD:MON,PAR:BDALARM")),
                    "interlock": self._ask("$CMD:MON,PAR:BDILK")}

    def monitor(self, ch):
        """Fast snapshot of one channel: VMON [V], IMON [uA], STAT mask."""
        return {"vmon_v": float(self.mon_ch(ch, "VMON")), "imon_ua": float(self.mon_ch(ch, "IMON")),
                "stat": parse_mask(self.mon_ch(ch, "STAT"))}

    def settings(self, ch):
        """All settable values of one channel as read back from the supply (numbers or text)."""
        out = {par: float(self.mon_ch(ch, par)) for par in NUMBERS}
        out["IMRANGE"] = self.mon_ch(ch, "IMRANGE").upper()
        out.update({par: self.mon_ch(ch, par) for par in SHOW_ONLY})
        return out

    # --- writing ------------------------------------------------------------------------
    def check_value(self, ch, par, value, imrange=None):
        """Return the problem with a new value as text, or '' if it is allowed.

        ``imrange`` = the current-monitor range that will be in use ("LOW"/"HIGH"; None = read it)."""
        if par == "IMRANGE":
            return "" if value in RANGES else f"IMRANGE must be one of {RANGES}"
        r, value = self.ranges[ch], float(value)
        if par == "VSET":
            top = min(self.max_vset_v, r["VMAX"])
            return "" if max(r["VMIN"], 0.0) <= value <= top else \
                f"VSET {value} V outside {max(r['VMIN'], 0.0)}-{top} V (operator limit {self.max_vset_v} V)"
        if par == "ISET":   # the ISET maximum depends on the current-monitor range (LOW: IMAXL, HIGH: IMAXH)
            imrange = imrange or self.mon_ch(ch, "IMRANGE").upper()
            imax = r["IMAXL"] if imrange.startswith("LOW") else r["IMAXH"]
            top = min(self.max_iset_ua, imax)
            return "" if r["IMIN"] <= value <= top else \
                f"ISET {value} uA outside {r['IMIN']}-{top} uA (operator limit {self.max_iset_ua} uA)"
        if par in ("RUP", "RDW"):
            lo, hi = RAMP_RANGE_V_S
            return "" if lo <= value <= hi else f"{par} {value} V/s outside {lo}-{hi} V/s"
        return f"{par} cannot be set here"

    def _set(self, ch, par, value=None):
        """Send one SET command; True if the supply answered #CMD:OK. Never retried."""
        command = f"$CMD:SET,CH:{int(ch)},PAR:{par}"
        if value is not None:
            command += ",VAL:" + SET_FORMAT[par].format(value)
        with self.lock:
            self.port.reset_input_buffer()
            self.port.write((command + "\r\n").encode("ascii"))
            answer = ""
            for _ in range(32):                       # skip stray lines until the #CMD answer
                answer = self.port.readline().decode("ascii", "replace")
                if not answer or answer.startswith("#CMD:"):
                    break
        self.log(f"{command} -> {answer.strip() or 'no answer'}")
        return answer.startswith("#CMD:OK")

    def apply(self, ch, new):
        """Write the changed settings of channel ``ch`` and read each one back.

        ``new`` = {parameter: value}, e.g. {"VSET": 185.0, "RUP": 5}; parameters IMRANGE, ISET, RUP, RDW, VSET. All values are checked
        first; if one is not allowed nothing is written. Returns a list of messages.
        """
        old = self.settings(ch)
        final = {**old, **new}                          # the settings after this Apply
        problems = [f"{par} cannot be set here" for par in new if par not in SET_FORMAT]
        problems += [p for par, v in new.items() if par in SET_FORMAT and
                     (p := self.check_value(ch, par, v, imrange=final["IMRANGE"]))]
        if "ISET" not in new and (p := self.check_value(ch, "ISET", final["ISET"], imrange=final["IMRANGE"])):
            problems.append(p + " in the new range: lower ISET too")
        if problems:
            return ["NOT written: " + "; ".join(problems)]
        msgs = []
        for par in SET_ORDER:                           # current limit first, voltage last
            if par not in new or new[par] == old[par]:
                continue
            ok = self._set(ch, par, new[par])
            back = self.mon_ch(ch, par)
            same = back.upper() == new[par] if par == "IMRANGE" else abs(float(back) - float(new[par])) < 0.01
            msgs.append(f"ch{ch} {par}: {old[par]} -> {new[par]} (read back {back})"
                        + ("" if ok and same else "  <-- CHECK: not confirmed"))
        return msgs or [f"ch{ch}: nothing changed"]

    def switch_on(self, ch):
        """Switch channel ``ch`` ON (it ramps to VSET at RUP). Refused if any alarm is set."""
        board, stat = self.board_status(), parse_mask(self.mon_ch(ch, "STAT"))
        if board["alarm"] or stat & STAT_BAD:
            return [f"ch{ch} NOT switched on: board alarm {board['alarm']:#x}, channel status "
                    f"{stat_text(stat)}. Find the cause, then clear the alarm."]
        vset = float(self.mon_ch(ch, "VSET"))
        if vset > min(self.max_vset_v, self.ranges[ch]["VMAX"]):
            return [f"ch{ch} NOT switched on: VSET {vset} V is above the operator limit {self.max_vset_v} V"]
        ok = self._set(ch, "ON")
        return [f"ch{ch} ON sent (ramps to {vset} V)" + ("" if ok else "  <-- CHECK: supply did not answer OK")]

    def switch_off(self, ch):
        """Switch channel ``ch`` OFF (ramps down at RDW, or at once with PDWN = KILL after a trip)."""
        ok = self._set(ch, "OFF")
        return [f"ch{ch} OFF sent" + ("" if ok else "  <-- CHECK: supply did not answer OK")]

    def all_off(self):
        """OFF to every channel, one by one (not the group address)."""
        return [m for ch in self.channels for m in self.switch_off(ch)]

    def clear_alarm(self):
        """Clear the board alarms ($CMD:SET,PAR:BDCLR). Only after the cause is understood."""
        with self.lock:
            self.port.reset_input_buffer()
            self.port.write(b"$CMD:SET,PAR:BDCLR\r\n")
            answer = self.port.readline().decode("ascii", "replace")
        self.log(f"$CMD:SET,PAR:BDCLR -> {answer.strip() or 'no answer'}")
        return [f"clear alarm sent, answer {answer.strip() or 'none'}"]

    # --- log ----------------------------------------------------------------------------
    def log(self, text):
        """Append one time-stamped line to the daily HV log (plain text)."""
        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        with open(self.log_path, "a") as f:
            f.write(f"{stamp} {text}\n")
