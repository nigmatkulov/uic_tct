"""Fake instruments: practise and test everything without the lab.

The fake sensor has three strips (scope channels 2, 3, 4) along X, centred at
y = 114.5, 115.0, 115.5 mm. A laser spot at (x, y) gives each strip a negative pulse whose
size falls off with the distance to that strip (Gaussian, sigma 0.25 mm), plus noise.
Channel 1 is the laser sync: a positive step. NONE of these numbers describe the real
setup; they only make the software and the analysis notebooks run.
"""

import numpy as np

from .hv import HV
from .scope import Scope
from .scan import Rig
from .stages import Stages

STRIP_Y_MM = (114.5, 115.0, 115.5)


class FakeScopeInstrument:
    """Behaves like the small part of a pyvisa instrument that scope.Scope uses."""

    def __init__(self, settings, where=lambda: (155.0, 115.0), seed=1, laser_on=True):
        from .scope import REQUIRED_SETTINGS
        self.settings = {**REQUIRED_SETTINGS, **settings}
        self.where = where              # function returning the current (x, y) of the spot
        self.rng = np.random.default_rng(seed)
        self.laser_on = laser_on
        self.timeout = 10000
        self.fmt, self.source, self.n, self.dx, self.mode = "BYTE", 1, 1000, 1e-10, "NOR"
        self.wave = {}

    # pyvisa-like methods -----------------------------------------------------
    def write(self, cmd):
        if cmd.startswith(":WAVeform:FORMat"):
            self.fmt = cmd.split()[1]
        elif cmd.startswith(":WAVeform:POINts:MODE"):
            # NORMal: 1000-point record every 0.1 ns (interpolated, as tct observed);
            # RAW: the real 0.5 ns samples (2 GSa/s), 200 points over 100 ns
            self.mode = cmd.split()[1].upper()[:3]
            self.n, self.dx = (200, 5e-10) if self.mode == "RAW" else (1000, 1e-10)
        elif cmd.startswith(":WAVeform:SOURce"):
            self.source = int(cmd[-1])

    def query(self, cmd):
        if cmd.startswith(":DIGitize"):
            if not self.laser_on:
                raise TimeoutError("VI_ERROR_TMO")  # no sync -> no trigger
            self._digitize()
            return "1"
        transfer = {":WAVeform:FORMat?": self.fmt, ":WAVeform:UNSigned?": "1",
                    ":WAVeform:BYTeorder?": "LSBF", ":WAVeform:POINts:MODE?": self.mode,
                    ":WAVeform:POINts?": str(self.n)}
        if cmd in transfer:
            return transfer[cmd]
        if cmd == ":WAVeform:PREamble?":
            return ",".join(str(v) for v in self._preamble(self.source))
        for key, q in _QUERY_KEYS.items():
            if cmd == q and key in self.settings:
                return str(self.settings[key])
        name = {"*IDN?": "idn", "*OPT?": "options"}.get(cmd)
        if name:
            return self.settings.get(name, "")
        if cmd in _QUERY_KEYS.values():
            return ""
        return str(self.settings.get(_channel_key(cmd), "0"))

    def query_binary_values(self, cmd, datatype="B", container=np.array):
        # like the real scope: the stored trigger is converted to codes in the CURRENT format
        fmt, self.fmt = self.fmt, "WORD"
        p = self._preamble(self.source)
        self.fmt = fmt
        word = np.clip(np.round((self.wave[self.source] - p[8]) / p[7] + p[9]), 256, 65535)
        word = (word // 16 * 16).astype(np.uint16)   # guide p.666: at most 12 real bits
        if fmt == "WORD":
            return container(word)
        return container(np.clip(word >> 8, 1, 255).astype(np.uint8))  # BYTE = WORD truncated

    def clear(self):
        pass

    def close(self):
        pass

    # the fake physics --------------------------------------------------------
    def _preamble(self, ch):
        scale = float(self.settings.get(f"ch{ch}_scale", 0.02))
        offset = float(self.settings.get(f"ch{ch}_offset", 0.0))
        word = self.fmt == "WORD"
        y_inc = scale * 8 / (65536 if word else 256)
        y_ref = 32768 if word else 128
        return [1 if word else 0, 0, self.n, 1, self.dx, -10e-9, 0, y_inc, offset, y_ref]

    def _digitize(self):
        t_ns = np.arange(self.n) * self.dx * 1e9 - 10.0
        x, y = self.where()
        for ch in (1, 2, 3, 4):
            if ch == 1:   # sync: 0 -> 2.5 V step at 30 ns (+ a little jitter)
                t0 = 30 + self.rng.normal(0, 0.003)
                v = 2.5 / (1 + np.exp(-(t_ns - t0) / 0.1))
            else:         # strip: negative pulse, amplitude depends on distance to strip
                amp = 0.080 * np.exp(-0.5 * ((y - STRIP_Y_MM[ch - 2]) / 0.25) ** 2)
                amp *= self.rng.normal(1.0, 0.05)
                t0 = 50 + self.rng.normal(0, 0.02)
                rise = 1 / (1 + np.exp(-(t_ns - t0) / 0.2))
                v = -amp * rise * np.exp(-np.clip(t_ns - t0, 0, None) / 2.0)
            self.wave[ch] = v + self.rng.normal(0, 0.001 if ch > 1 else 0.02, self.n)


_QUERY_KEYS = {"acquire_type": ":ACQuire:TYPE?", "acquire_mode": ":ACQuire:MODE?",
               "sample_rate": ":ACQuire:SRATe?", "timebase_scale": ":TIMebase:SCALe?",
               "timebase_position": ":TIMebase:POSition?", "trigger_mode": ":TRIGger:MODE?",
               "trigger_sweep": ":TRIGger:SWEep?", "trigger_source": ":TRIGger:EDGE:SOURce?",
               "trigger_level": ":TRIGger:EDGE:LEVel?", "trigger_slope": ":TRIGger:EDGE:SLOPe?"}


def _channel_key(cmd):
    """':CHANnel2:SCALe?' -> 'ch2_scale'"""
    part = cmd.strip(":?").split(":")
    return f"ch{part[0][-1]}_{part[1].lower()}"


class FakeAxis:
    """One fake Zaber axis: moves instantly, already homed."""

    class _Settings:
        def __init__(self, values):
            self.values = values

        def get(self, name, unit=None):
            return self.values[name]

    def __init__(self, position, maxspeed, accel):
        self.pos = position
        self.settings = self._Settings({"maxspeed": maxspeed, "motion.accelonly": accel,
                                        "motion.decelonly": accel})
        self.moves = []

    def is_homed(self):
        return True

    def get_position(self, unit=None):
        return self.pos

    def move_absolute(self, value, unit=None, wait_until_idle=True):
        self.moves.append(value)
        self.pos = value

    def stop(self, wait_until_idle=False):
        pass


class FakeHVPort:
    """Answers CAEN commands like a DT5519E with the channel ON at a fixed voltage."""

    def __init__(self, vset=150.0, imon=0.3, board="DT5519E"):
        self.values = {"VSET": vset, "VMON": vset, "IMON": imon, "STAT": 1}
        self.board, self.reply, self.sent = board, "", []
        self.garbled = []                      # tests: bad lines returned before the real answers

    def write(self, data):
        cmd = data.decode().strip()
        self.sent.append(cmd)
        if "PAR:BDNAME" in cmd:
            self.reply = f"#CMD:OK,VAL:{self.board}\r\n"
        elif "PAR:BDALARM" in cmd:
            self.reply = "#CMD:OK,VAL:0\r\n"
        elif cmd.startswith("$CMD:MON"):
            par = cmd.split("PAR:")[1]
            self.reply = f"#CMD:OK,VAL:{self.values[par]};\r\n"   # the real DT5519EN ends values with ";"
        else:  # SET
            par = cmd.split("PAR:")[1]
            if par.startswith("VSET"):
                v = float(par.split("VAL:")[1])
                self.values["VSET"] = self.values["VMON"] = v
            elif par == "OFF":
                self.values["STAT"] = 0
            self.reply = "#CMD:OK\r\n"
        return len(data)

    def readline(self):
        if self.garbled:                       # tests: answers that a real port can give
            self.reply, out = "", self.garbled.pop(0)
            if isinstance(out, Exception):
                raise out
            return out.encode()
        out, self.reply = self.reply.encode(), b""
        return out

    def reset_input_buffer(self):
        self.reply = ""

    def close(self):
        pass


def fake_rig(lab, run, seed=1, with_hv=True, laser_on=True):
    """A Rig made of fake instruments. ``lab``/``run`` are the loaded TOML dicts."""
    st = lab["stages"]
    axes = {a: FakeAxis(st["operational_limits_mm"][a][0] + 1.0, st["maxspeed_mm_s"][a],
                        st["accel_mm_s2"][a]) for a in ("x", "y", "z")}
    stages = Stages(st, axes=axes)
    inst = FakeScopeInstrument(run["scope"]["expected"], seed=seed, laser_on=laser_on,
                               where=lambda: (axes["x"].pos, axes["y"].pos))
    scope = Scope("fake", instrument=inst)
    hv = HV(lab["hv"], port=FakeHVPort()) if with_hv else None
    return Rig(scope, stages, hv)
