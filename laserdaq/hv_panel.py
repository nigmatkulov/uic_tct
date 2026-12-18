"""HV panel: a small Jupyter GUI (ipywidgets) for the operator of the CAEN DT5519EN.

Used by notebooks/05_hv_panel.ipynb. One column per channel:
  monitor (VMON, IMON, status, refreshed every ``poll_s``), read-back settings,
  edit boxes (VSET, ISET, ramp up, ramp down, current range LOW/HIGH) + Apply, ON (needs the 'arm' tick) and OFF.
Deliberately small: no trip/power-down editing, no group commands, no EEPROM or firmware.
Top row: Connect, Disconnect (frees the port for a run), Clear alarm (needs 'arm'), ALL OFF.
All logic and all checks are in hv_control.HVControl; this file only draws and calls it.
"""

import threading
import time
from pathlib import Path

import ipywidgets as w
from IPython.display import display

from .hv import STAT_BAD
from .hv_control import RANGES, stat_text

# The values an operator changes (plus the current range, a LOW/HIGH menu below). Trip and
# power-down mode are shown, not edited (they stay as configured).
EDIT = {"VSET": ("VSET [V]", 1.0), "ISET": ("ISET [uA]", 1.0), "RUP": ("Ramp up [V/s]", 1.0),
        "RDW": ("Ramp down [V/s]", 1.0)}
STYLE = {"description_width": "110px"}


def _colour(stat):
    """Background colour of the status box: red alarm, orange ramping, green ON, grey OFF."""
    if stat & STAT_BAD:
        return "#f4a6a6"
    if stat & 0x6:
        return "#ffd27f"
    return "#a8e6a3" if stat & 0x1 else "#dddddd"


class Panel:
    """Parameters: ``make_control`` = function that returns a connected HVControl (it opens the
    port); ``channels`` and ``labels`` = which channels to show and their names; ``poll_s`` =
    monitor period [s]; ``record_every_s`` = how often VMON/IMON/STAT go into the SQLite file
    (also at once when a status changes)."""

    def __init__(self, make_control, channels=(0, 1, 2, 3), labels=None, poll_s=3.0, record_every_s=10.0):
        self.make_control, self.channels = make_control, tuple(channels)
        self.labels = labels or {}
        self.poll_s, self.record_every_s = poll_s, record_every_s
        self.max_failures = 3                 # consecutive failed reads = connection lost
        self.hv, self.thread, self.stop = None, None, threading.Event()
        self.messages = []
        self.board = w.HTML("not connected")
        self.msg = w.HTML()
        connect, disconnect = w.Button(description="Connect"), w.Button(description="Disconnect")
        reconnect = w.Button(description="Reconnect")
        self.arm_clear = w.Checkbox(description="arm", indent=False, layout=w.Layout(width="60px"))
        clear = w.Button(description="Clear alarm")
        all_off = w.Button(description="ALL OFF", button_style="danger")
        connect.on_click(lambda _: self.connect())
        disconnect.on_click(lambda _: self.disconnect())
        reconnect.on_click(lambda _: self.reconnect())
        clear.on_click(lambda _: self._clear())
        all_off.on_click(lambda _: self._do(lambda: self.hv.all_off()))
        self.cols = {ch: self._column(ch) for ch in self.channels}
        top = w.HBox([connect, disconnect, reconnect, self.arm_clear, clear, all_off])
        self.ui = w.VBox([top, self.board, w.HBox([c["box"] for c in self.cols.values()]), self.msg])

    # --- layout of one channel ----------------------------------------------------------
    def _column(self, ch):
        c = {"title": w.HTML(f"<b>Ch {ch}</b> {self.labels.get(ch, '')}"),
             "stat": w.HTML(), "mon": w.HTML(), "set": w.HTML(),
             "edit": {par: w.FloatText(description=text, step=step, style=STYLE, layout=w.Layout(width="230px"))
                      for par, (text, step) in EDIT.items()},
             "arm": w.Checkbox(description="arm ON", indent=False, layout=w.Layout(width="80px"))}
        c["edit"]["IMRANGE"] = w.Dropdown(options=RANGES, description="I range", style=STYLE,
                                          layout=w.Layout(width="230px"))   # LOW: 1 nA steps up to 300 uA
        apply, on, off = w.Button(description="Apply"), w.Button(description="ON", button_style="success"), \
            w.Button(description="OFF", button_style="warning")
        apply.on_click(lambda _: self._do(lambda: self._apply(ch)))
        on.on_click(lambda _: self._on(ch))
        off.on_click(lambda _: self._do(lambda: self.hv.switch_off(ch)))
        c["box"] = w.VBox([c["title"], c["stat"], c["mon"], c["set"], *c["edit"].values(),
                           apply, w.HBox([c["arm"], on, off])],
                          layout=w.Layout(border="1px solid #999", padding="6px", margin="3px"))
        return c

    # --- actions ------------------------------------------------------------------------
    def connect(self):
        if self.hv is not None:
            return self._say(["already connected"])
        try:
            self.hv = self.make_control()
        except Exception as error:           # port busy, wrong board, ...: show it, change nothing
            return self._say([f"connect FAILED: {error}"])
        b = self.hv.board
        self.board.value = f"<b>{b['BDNAME']}</b> serial {b['BDSNUM']}, firmware {b['BDFREL']}"
        for ch in self.channels:
            self._load_settings(ch)
        self.stop.clear()
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()
        self._say(["connected; settings read from the supply into the edit boxes"])

    def disconnect(self):
        """Stop the monitor and close the port. The outputs stay as they are."""
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=10 * self.poll_s)
        if self.hv is not None:
            try:                                 # the port may already be gone (cable, USB reset)
                self.hv.log("disconnected")
                self.hv.close()
            except Exception as error:
                self._say([f"closing the old connection: {error} (ignored)"])
        self.hv, self.thread = None, None
        self.board.value = "not connected (port free for a run)"
        self._say(["disconnected: the HV outputs are unchanged"])

    def reconnect(self):
        """Close whatever is left of the old connection and connect again. Only READS: the device
        keeps its state (use after a lost connection, a kernel restart, a reboot or a code update)."""
        self.disconnect()
        self.connect()

    def _do(self, action):
        """Run one action of HVControl and show its messages (and any error)."""
        if self.hv is None:
            return self._say(["not connected"])
        try:
            self._say(action())
        except Exception as error:
            self._say([f"FAILED: {error}"])
        for ch in self.channels:
            self._load_settings(ch, edit=False)

    def _apply(self, ch):
        new = {par: box.value for par, box in self.cols[ch]["edit"].items()}
        return self.hv.apply(ch, new)

    def _on(self, ch):
        arm = self.cols[ch]["arm"]
        if not arm.value:
            return self._say([f"ch{ch}: tick 'arm ON' first"])
        arm.value = False                   # one tick = one ON
        self._do(lambda: self.hv.switch_on(ch))

    def _clear(self):
        if not self.arm_clear.value:
            return self._say(["tick 'arm' next to Clear alarm first"])
        self.arm_clear.value = False
        self._do(lambda: self.hv.clear_alarm())

    # --- display ------------------------------------------------------------------------
    def _load_settings(self, ch, edit=True):
        """Read the settings back; show them, and (on connect) copy them into the edit boxes."""
        try:
            s = self.hv.settings(ch)
        except Exception as error:
            return self._say([f"ch{ch} read FAILED: {error}"])
        c = self.cols[ch]
        c["set"].value = (f"<small>set: {s['VSET']:.2f} V, {s['ISET']:.2f} uA, up {s['RUP']:.0f} / down "
                          f"{s['RDW']:.0f} V/s, trip {s['TRIP']} s, {s['PDWN']}, I range {s['IMRANGE']}, "
                          f"polarity {s['POL']}</small>")
        if edit:
            for par, box in c["edit"].items():
                box.value = s[par]

    def _poll(self):
        """Background loop: monitor values of every channel and the board, every poll_s."""
        last_record, last_stat, failures = 0.0, None, 0
        while not self.stop.is_set():
            try:
                board = self.hv.board_status()
                snaps = {}
                for ch in self.channels:
                    m = snaps[ch] = self.hv.monitor(ch)
                    c = self.cols[ch]
                    c["stat"].value = (f"<div style='background:{_colour(m['stat'])};padding:3px'>"
                                       f"{stat_text(m['stat'])}</div>")
                    c["mon"].value = f"<b>VMON {m['vmon_v']:.2f} V &nbsp; IMON {m['imon_ua']:.4f} uA</b>"
                alarm = "none" if not board["alarm"] else f"<span style='color:red'>{board['alarm']:#x}</span>"
                stamp = time.strftime("%H:%M:%S")
                self.board.value = (f"<b>{self.hv.board['BDNAME']}</b> serial {self.hv.board['BDSNUM']}, "
                                    f"firmware {self.hv.board['BDFREL']} | interlock {board['interlock']} | "
                                    f"board alarm {alarm} | read {stamp}")
                stat = [snaps[ch]["stat"] for ch in self.channels]
                if time.time() - last_record >= self.record_every_s or stat != last_stat:
                    self.hv.record(snaps)
                    last_record, last_stat = time.time(), stat
                failures = 0
            except Exception as error:   # show it and keep trying; the outputs are not touched
                failures += 1
                self._say([f"monitor read failed ({failures}/{self.max_failures}): {error}"])
                if failures >= self.max_failures:
                    self.board.value = ("<b style='color:red'>connection LOST</b>: the supply keeps its "
                                        "state. Press Reconnect (it only reads).")
                    self._say(["connection LOST: monitor stopped. Press Reconnect."])
                    return
            self.stop.wait(self.poll_s)

    def _say(self, lines):
        stamp = time.strftime("%H:%M:%S")
        self.messages = [f"{stamp} {line}" for line in lines] + self.messages
        self.messages = self.messages[:12]
        self.msg.value = "<pre style='margin:0'>" + "\n".join(self.messages) + "</pre>"

    def show(self):
        display(self.ui)


def plot_record(path="output/hv_log/hv.sqlite3", channels=(0,), hours=2.0):
    """VMON and IMON against time from the HV record (``hours`` = the last hours; None = all)."""
    import matplotlib.pyplot as plt
    from . import plotting
    from .hv_control import read_record
    if not Path(path).exists():
        print(f"No HV record {path} yet: press Connect in the panel, it starts recording.")
        return
    plotting.use_style()
    t0 = time.time() - 3600.0 * hours if hours else None
    fig, ax = plt.subplots(1, 2, figsize=plotting.size(1, 2))
    for ch in channels:
        r = read_record(path, ch, t0_s=t0)
        if not r["time_s"].size:
            continue
        t_h = (r["time_s"] - time.time()) / 3600.0                # hours before now (negative)
        ax[0].plot(t_h, r["vmon_v"], label=f"ch{ch}")
        ax[1].plot(t_h, r["imon_ua"], label=f"ch{ch}")
    now = time.strftime("%Y-%m-%d %H:%M")
    ax[0].set(xlabel=f"time - {now} [h]", ylabel="VMON [V]")
    ax[1].set(xlabel=f"time - {now} [h]", ylabel="IMON [uA]")
    ax[0].legend()
    plotting.show()
