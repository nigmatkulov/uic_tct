"""Laser panel: a small Jupyter GUI (ipywidgets) for the operator of the PILAS laser.

Used by notebooks/05b_laser_panel.ipynb. Shows the laser state (mState?, every ``poll_s``),
lets the operator set trigger source, internal frequency, tune mode and tune (Apply), switch
the emission ON (needs the 'arm' tick) and OFF, and load / save named presets
(configs/laser_presets.toml) that runs check against. All logic is in laser.LaserControl.
"""

import threading
import time

import ipywidgets as w
from IPython.display import display

from .laser import PRESET_KEYS, TRIGGER, TUNE_MODE, load_presets, save_preset

STYLE = {"description_width": "130px"}
LAYOUT = w.Layout(width="320px")
UNITS = {"Hz": 1, "kHz": 1_000, "MHz": 1_000_000}   # frequency box: number x unit (presets store Hz)


def with_unit(hz):
    """1000000 -> (1.0, 'MHz'), 25000 -> (25.0, 'kHz'), 50 -> (50.0, 'Hz')."""
    unit = "MHz" if hz >= 1e6 else "kHz" if hz >= 1e3 else "Hz"
    return hz / UNITS[unit], unit


class LaserPanel:
    """Parameters: ``make_control`` = function returning a connected LaserControl (opens the port);
    ``presets_file`` = the presets TOML; ``poll_s`` = refresh period [s]."""

    def __init__(self, make_control, presets_file="configs/laser_presets.toml", poll_s=2.0):
        self.make_control, self.presets_file, self.poll_s = make_control, presets_file, poll_s
        self.max_failures = 3                 # consecutive failed reads = connection lost
        self.laser, self.thread, self.stop, self.messages = None, None, threading.Event(), []
        self.info, self.state, self.msg = w.HTML("not connected"), w.HTML(), w.HTML()
        self.edit = {"ts": w.Dropdown(options=[(t, k) for k, t in TRIGGER.items()], description="trigger", style=STYLE, layout=LAYOUT),
                     "f": w.FloatText(description="frequency", style=STYLE, layout=w.Layout(width="240px")),
                     "tm": w.Dropdown(options=[(t, k) for k, t in TUNE_MODE.items()], description="tune mode", style=STYLE, layout=LAYOUT),
                     "tune": w.BoundedFloatText(description="tune [%]", min=0.0, max=100.0, step=0.1,
                                                style=STYLE, layout=LAYOUT)}   # 100 % = low amplitude
        self.unit = w.Dropdown(options=list(UNITS), value="Hz", layout=w.Layout(width="75px"))
        self.arm = w.Checkbox(description="arm ON", indent=False, layout=w.Layout(width="80px"))
        self.preset = w.Dropdown(description="preset", style=STYLE, layout=LAYOUT)
        self.name = w.Text(description="save as", value="default", style=STYLE, layout=LAYOUT)
        buttons = {"Connect": self.connect, "Disconnect": self.disconnect, "Reconnect": self.reconnect,
                   "Apply": lambda: self._do(lambda: self.laser.apply(self._values())),
                   "Emission ON": self._on, "Emission OFF": lambda: self._do(lambda: self.laser.emission(False)),
                   "Load preset": self._load, "Save current": self._save}
        styles = {"Emission ON": "danger", "Emission OFF": "success"}
        b = {}
        for text, action in buttons.items():
            b[text] = w.Button(description=text, button_style=styles.get(text, ""))
            b[text].on_click(lambda _, action=action: action())
        self.ui = w.VBox([w.HBox([b["Connect"], b["Disconnect"], b["Reconnect"]]), self.info, self.state,
                          w.HBox([w.VBox([self.edit["ts"], w.HBox([self.edit["f"], self.unit]),
                                          self.edit["tm"], self.edit["tune"], b["Apply"]]),
                                  w.VBox([self.preset, b["Load preset"], self.name, b["Save current"]])]),
                          w.HBox([self.arm, b["Emission ON"], b["Emission OFF"]]), self.msg])
        self._refresh_presets()

    # --- actions ------------------------------------------------------------------------
    def connect(self):
        if self.laser is not None:
            return self._say(["already connected"])
        try:
            self.laser = self.make_control()
            self.info.value = f"<small>{self.laser.info()}</small>"
            self._fill(self.laser.settings())
        except Exception as error:
            if self.laser is not None:        # opened but could not read: free the port again
                try:
                    self.laser.close()
                except Exception:
                    pass
            self.laser = None
            return self._say([f"connect FAILED: {error}"])
        self.stop.clear()
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()
        self._say(["connected; settings read from the laser into the edit boxes"])

    def disconnect(self):
        """Stop the monitor and close the port. The laser keeps its settings and emission state."""
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=10 * self.poll_s)
        if self.laser is not None:
            try:                                 # the port may already be gone (cable, USB reset)
                self.laser.log("disconnected")
                self.laser.close()
            except Exception as error:
                self._say([f"closing the old connection: {error} (ignored)"])
        self.laser, self.thread = None, None
        self.info.value = "not connected (port free for a run)"
        self._say(["disconnected: the laser keeps its settings and emission state"])

    def reconnect(self):
        """Close whatever is left of the old connection and connect again. Only READS: the device
        keeps its state (use after a lost connection, a kernel restart, a reboot or a code update)."""
        self.disconnect()
        self.connect()

    def _values(self):
        values = {k: (round(box.value, 1) if k == "tune" else int(box.value)) for k, box in self.edit.items()}
        values["f"] = int(round(self.edit["f"].value * UNITS[self.unit.value]))   # always Hz for the laser
        return values

    def _do(self, action):
        if self.laser is None:
            return self._say(["not connected"])
        try:
            self._say(action())
        except Exception as error:
            self._say([f"FAILED: {error}"])

    def _on(self):
        if not self.arm.value:
            return self._say(["tick 'arm ON' first"])
        self.arm.value = False                  # one tick = one ON
        self._do(lambda: self.laser.emission(True))

    def _load(self):
        """Write the chosen preset to the laser (the emission is not changed)."""
        presets = load_presets(self.presets_file)
        if self.preset.value not in presets:
            return self._say(["no preset chosen"])
        p = presets[self.preset.value]
        self._fill(p)
        self._do(lambda: [f"preset {self.preset.value}:"] + self.laser.apply({k: p[k] for k in PRESET_KEYS}))

    def _save(self):
        """Read the laser NOW and store its settings under the typed name."""
        if self.laser is None:
            return self._say(["not connected"])
        try:
            values = self.laser.settings()
            save_preset(self.name.value.strip(), values, self.presets_file)
        except Exception as error:
            return self._say([f"save FAILED: {error}"])
        self.laser.log(f"saved preset {self.name.value.strip()}: {values}")
        self._refresh_presets()
        self._say([f"saved preset {self.name.value.strip()}: {values} in {self.presets_file}"])

    # --- display ------------------------------------------------------------------------
    def _fill(self, values):
        for k, box in self.edit.items():
            box.value = round(float(values[k]), 1) if k == "tune" else int(values[k])
        self.edit["f"].value, self.unit.value = with_unit(int(values["f"]))

    def _refresh_presets(self):
        names = list(load_presets(self.presets_file))
        self.preset.options = names
        self.preset.value = "default" if "default" in names else (names[0] if names else None)

    def _poll(self):
        failures = 0
        while not self.stop.is_set():
            try:
                st = self.laser.state()
                on = st["emission"]
                colour = "#f4a6a6" if on else "#dddddd"
                f_int, f_ext = with_unit(st["frequency_hz"]), with_unit(st["ext_frequency_hz"])
                self.state.value = (
                    f"<div style='background:{colour};padding:4px'><b>emission {'ON' if on else 'OFF'}</b> | "
                    f"interlock field {st['interlock']} | trigger {TRIGGER.get(st['trigger_source'])} | "
                    f"f {f_int[0]:g} {f_int[1]} (external measured {f_ext[0]:g} {f_ext[1]}) | "
                    f"tune {TUNE_MODE.get(st['tune_mode'])} {st['tune']:.2f} % | TEC {'on' if st['tec_on'] else 'OFF'}, "
                    f"diode temp {'ok' if st['diode_temp_ok'] else '<b>BAD</b>'}, head {st['head_temp_raw'] / 100:.2f} C"
                    f" | read {time.strftime('%H:%M:%S')}</div>")
                failures = 0
            except Exception as error:
                failures += 1
                self._say([f"monitor read failed ({failures}/{self.max_failures}): {error}"])
                if failures >= self.max_failures:
                    self.state.value = ("<b style='color:red'>connection LOST</b>: the laser keeps its "
                                        "settings and emission. Press Reconnect (it only reads).")
                    self._say(["connection LOST: monitor stopped. Press Reconnect."])
                    return
            self.stop.wait(self.poll_s)

    def _say(self, lines):
        stamp = time.strftime("%H:%M:%S")
        self.messages = ([f"{stamp} {line}" for line in lines] + self.messages)[:12]
        self.msg.value = "<pre style='margin:0'>" + "\n".join(self.messages) + "</pre>"

    def show(self):
        display(self.ui)
