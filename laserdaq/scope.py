"""Agilent / Keysight InfiniiVision MSO7104B oscilloscope over pyvisa.

All SCPI commands used here are defined in the "Agilent InfiniiVision 7000B Series
Oscilloscopes Programmer's Guide" (publication 9018-06827); page numbers are given next
to each command. The settings themselves (V/div, offset, trigger, timebase ...) are made by
the operator on the front panel. This code only READS them back and refuses to take data
if they differ from the run configuration. The only commands that change the scope are
listed in WRITE_COMMANDS below.

Waveform data
-------------
For each acquisition we send ``:DIGitize CHAN1,CHAN2,CHAN3,CHAN4`` (p.146). The scope waits
for one trigger, captures all four channels at the same time and then STOPS. We then read
each channel with ``:WAVeform:SOURce`` (p.678) + ``:WAVeform:DATA?`` (p.666).

The data come as integer codes. Conversion to physics units uses the 10-number preamble
(``:WAVeform:PREamble?``, p.673), one per channel:

    voltage_V = (code - y_reference) * y_increment + y_origin
    time_s    = (index - x_reference) * x_increment + x_origin

Special codes (:WAVeform:DATA, p.666-667): 0 = hole (no data), 1 = clipped low, 255 (BYTE) / 65535 (WORD) =
clipped high.  ``:DIGitize`` leaves the scope stopped, so ``close()`` sends ``:RUN`` (p.170).
"""

import math
import time

import numpy as np

# Preamble field names in the order the scope sends them (p.673).
PREAMBLE_FIELDS = ("format", "type", "points", "count", "x_increment", "x_origin",
                   "x_reference", "y_increment", "y_origin", "y_reference")

# Every command that changes the scope state. Nothing else is ever written.
WRITE_COMMANDS = (":WAVeform:FORMat", ":WAVeform:POINts:MODE", ":WAVeform:POINts",
                  ":WAVeform:UNSigned", ":WAVeform:BYTeorder", ":WAVeform:SOURce",
                  ":DIGitize", ":RUN")


def settings_queries(channels):
    """Read-only queries whose answers describe the measurement setup.

    The answers are stored in every data file and compared with the run config.
    """
    q = {"idn": "*IDN?",                       # p.118
         "options": "*OPT?",                   # p.121 (shows SGM if segmented memory exists)
         "acquire_type": ":ACQuire:TYPE?",     # p.192
         "acquire_mode": ":ACQuire:MODE?",     # p.183
         "sample_rate": ":ACQuire:SRATe?",     # p.191
         "timebase_scale": ":TIMebase:SCALe?",     # p.500
         "timebase_position": ":TIMebase:POSition?",  # p.496
         "trigger_mode": ":TRIGger:MODE?",     # p.512
         "trigger_sweep": ":TRIGger:SWEep?",   # p.516, must be NORM (no fake auto triggers)
         "trigger_source": ":TRIGger:EDGE:SOURce?",  # p.544
         "trigger_level": ":TRIGger:EDGE:LEVel?",    # p.541
         "trigger_slope": ":TRIGger:EDGE:SLOPe?"}    # p.543
    for ch in channels:
        c = f":CHANnel{ch}"
        q[f"ch{ch}_scale"] = c + ":SCALe?"           # p.230, volts per division
        q[f"ch{ch}_offset"] = c + ":OFFSet?"         # p.222, volts at centre of screen
        q[f"ch{ch}_coupling"] = c + ":COUPling?"     # p.217
        q[f"ch{ch}_impedance"] = c + ":IMPedance?"   # p.219, FIFTy = 50 Ohm, ONEMeg = 1 MOhm
        q[f"ch{ch}_probe"] = c + ":PROBe?"           # p.223
        q[f"ch{ch}_bwlimit"] = c + ":BWLimit?"       # p.216, 1 = 25 MHz filter on
    return q


# Settings that every run needs, whatever the run file says. A wrong value here would
# silently change the data: averaging (p.192), equivalent-time or segmented mode (p.183),
# automatic triggers without laser (p.516), wrong trigger source.
REQUIRED_SETTINGS = {"acquire_type": "NORM", "acquire_mode": "RTIM", "trigger_sweep": "NORM",
                     "trigger_source": "CHAN1"}


def _same(got, want):
    try:
        return math.isclose(float(got), float(want), rel_tol=1e-6, abs_tol=1e-15)
    except (TypeError, ValueError):
        a, b = str(got).strip().upper(), str(want).strip().upper()
        return bool(a) and bool(b) and (a.startswith(b) or b.startswith(a))


def compare_settings(observed, expected):
    """Return a list of human-readable differences (empty list = all good).

    Numbers must agree to 1 part in a million (relative). Text is compared without case,
    and the scope's short form counts as equal ("FIFT" == "FIFTy", "NORM" == "NORMal").
    REQUIRED_SETTINGS are always checked in addition to ``expected``.
    """
    problems = []
    for key, want in {**REQUIRED_SETTINGS, **expected}.items():
        got = observed.get(key)
        if not _same(got, want):
            problems.append(f"{key}: scope says {got!r}, run config expects {want!r}")
    return problems


class Scope:
    """One open connection to the oscilloscope.

    Parameters
    ----------
    resource : VISA resource string, e.g. "USB0::0x0957::0x175D::MY50341032::0::INSTR"
    timeout_s : how long one query may take; a :DIGitize waiting for a trigger that never
                comes (laser off!) ends with an error after this time.
    instrument : only for tests: an object that behaves like a pyvisa instrument.
    """

    def __init__(self, resource, timeout_s=10.0, instrument=None):
        if instrument is None:
            import pyvisa  # imported here so tests run without pyvisa installed
            instrument = pyvisa.ResourceManager().open_resource(resource)
        self.inst = instrument
        self.inst.timeout = int(timeout_s * 1000)  # pyvisa wants milliseconds
        self.channels = (1, 2, 3, 4)
        self.dtype = np.uint8

    # -- set-up ---------------------------------------------------------------
    def read_settings(self, channels=(1, 2, 3, 4)):
        """Ask every read-only settings query; return {name: answer string}."""
        return {k: self.inst.query(cmd).strip() for k, cmd in settings_queries(channels).items()}

    def setup_transfer(self, channels=(1, 2, 3, 4), fmt="BYTE", points_mode="NORMal",
                       points=1000):
        """Choose how waveforms are transferred, and check the scope accepted it."""
        if fmt not in ("BYTE", "WORD"):
            raise ValueError("fmt must be BYTE or WORD")
        self.channels = tuple(channels)
        self.dtype = np.uint8 if fmt == "BYTE" else np.uint16
        for cmd in (f":WAVeform:FORMat {fmt}", ":WAVeform:UNSigned 1",
                    ":WAVeform:BYTeorder LSBFirst", f":WAVeform:POINts:MODE {points_mode}",
                    f":WAVeform:POINts {points}"):
            self.inst.write(cmd)
        readback = {"format": ":WAVeform:FORMat?", "unsigned": ":WAVeform:UNSigned?",
                    "byteorder": ":WAVeform:BYTeorder?", "points_mode": ":WAVeform:POINts:MODE?",
                    "points": ":WAVeform:POINts?"}
        self.transfer = {k: self.inst.query(q).strip() for k, q in readback.items()}
        want = {"format": fmt, "unsigned": "1", "byteorder": "LSBFirst",
                "points_mode": points_mode}
        bad = [k for k, v in want.items() if not _same(self.transfer[k], v)]
        if bad:
            raise RuntimeError(f"scope did not accept transfer settings {bad}: {self.transfer}")
        return self.transfer

    # -- data -----------------------------------------------------------------
    def acquire(self, n):
        """Take n triggers. Returns (codes, preambles, times).

        codes     : array [n, n_channels, n_samples] of uint8/uint16 scope codes
        preambles : array [n_channels, 10] (scale of each channel, see PREAMBLE_FIELDS)
        times     : array [n] Unix time (s) when each acquisition finished
        """
        sources = ",".join(f"CHANnel{c}" for c in self.channels)
        codes, times, preambles = [], np.zeros(n), None
        for i in range(n):
            try:
                # All commands of this scope are sequential (p.859): *OPC? answers only
                # after :DIGitize has finished, so this waits for exactly one trigger.
                self.inst.query(f":DIGitize {sources};*OPC?")
            except BaseException as error:   # also Ctrl-C
                self.inst.clear()  # device clear halts a :DIGitize in progress (p.146)
                if isinstance(error, KeyboardInterrupt):
                    raise
                raise RuntimeError("no trigger within the timeout: is the laser sync "
                                   "on Ch1?") from error
            times[i] = time.time()
            one = self.read_waveforms()
            if preambles is None:  # scale of each channel, read after the first trigger
                preambles = np.array([self.preamble(c) for c in self.channels])
                self._check_preamble(preambles)
            codes.append(np.array(one, dtype=self.dtype))
        # read the scale again: if someone turned a knob during the point, stop
        if not np.array_equal(preambles, np.array([self.preamble(c) for c in self.channels])):
            raise RuntimeError("scope scale changed during the point (front panel touched?)")
        return np.array(codes), preambles, times

    def _check_preamble(self, p):
        """Preamble format must match BYTE/WORD, type NORMAL (0), count 1 (p.673)."""
        fmt = 0 if self.dtype == np.uint8 else 1
        if np.any(p[:, 0] != fmt) or np.any(p[:, 1] != 0) or np.any(p[:, 3] != 1):
            raise RuntimeError(f"unexpected preamble (format/type/count): {p[:, :4].tolist()}")

    def read_waveforms(self):
        """Read every channel of the acquisition already in the scope -> [n_ch, n_samples].

        The scope is stopped after :DIGitize, so this can be called again (for example with
        another format) and returns the SAME trigger. Test T2 uses this.
        """
        datatype = "B" if self.dtype == np.uint8 else "H"
        one = []
        for c in self.channels:
            self.inst.write(f":WAVeform:SOURce CHANnel{c}")
            one.append(self.inst.query_binary_values(":WAVeform:DATA?", datatype=datatype,
                                                     container=np.array))
        return np.array(one, dtype=self.dtype)

    def preamble(self, channel):
        """The 10 preamble numbers of one channel in the current transfer format."""
        self.inst.write(f":WAVeform:SOURce CHANnel{channel}")
        return [float(v) for v in self.inst.query(":WAVeform:PREamble?").split(",")]

    def close(self):
        """Restart free-running acquisition (the scope is stopped after :DIGitize)."""
        try:
            self.inst.write(":RUN")
        finally:
            self.inst.close()


def code_flags(codes, previous=None, near_rail=2):
    """Quality flags per waveform and channel (array [n, n_channels], uint8 bits).

    bit 0 (1)  : waveform contains a hole (code 0)
    bit 1 (2)  : clipped low  (code 1)       -> signal went below the screen
    bit 2 (4)  : clipped high (max code)     -> signal went above the screen
    bit 3 (8)  : within `near_rail` codes of either edge of the screen
    bit 4 (16) : identical to the previous acquisition (stale data?)
    """
    if codes.dtype not in (np.uint8, np.uint16):   # an int64 copy would make every sample "near rail"
        raise TypeError(f"code_flags needs raw uint8/uint16 scope codes, got {codes.dtype}")
    top = np.iinfo(codes.dtype).max
    f = np.zeros(codes.shape[:2], dtype=np.uint8)
    f |= np.any(codes == 0, axis=-1) * np.uint8(1)
    f |= np.any(codes == 1, axis=-1) * np.uint8(2)
    f |= np.any(codes == top, axis=-1) * np.uint8(4)
    step = 1 if top == 255 else 256  # one 8-bit step expressed in codes
    near = (codes <= 1 + near_rail * step) | (codes >= top - near_rail * step)
    f |= np.any(near, axis=-1) * np.uint8(8)
    same = np.zeros(codes.shape[:2], dtype=bool)
    same[1:] = np.all(codes[1:] == codes[:-1], axis=-1)
    if previous is not None:
        same[0] = np.all(codes[0] == previous, axis=-1)
    f |= same * np.uint8(16)
    return f


def to_volts(codes, preambles):
    """Convert codes [..., n_channels, n_samples] to volts (holes become NaN)."""
    p = np.asarray(preambles, dtype=float)
    # preambles have no waveform axis: [ch,10] or [points,ch,10]. Insert it so that
    # point i always uses its own scale, e.g. codes [P,n_wf,ch,S] with preamble [P,ch,10].
    while p.ndim < codes.ndim:
        p = np.expand_dims(p, -3)
    y_inc, y_org, y_ref = p[..., 7, None], p[..., 8, None], p[..., 9, None]
    v = (codes.astype(float) - y_ref) * y_inc + y_org
    return np.where(codes == 0, np.nan, v)


def time_axis(preamble, n_samples):
    """Sample times in seconds for one channel's preamble."""
    p = np.asarray(preamble, dtype=float)
    return (np.arange(n_samples) - p[6]) * p[4] + p[5]
