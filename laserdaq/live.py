"""Live 2 x 2 amplitude maps while an XY scan runs (used by notebooks/03_xy_scan.ipynb).

``take_points(..., on_point=LiveMaps(...))`` calls the object after every finished point.
It keeps the mean amplitude of each point and redraws the maps every ``every`` points.
Drawing never stops the run: a drawing error is printed and the scan goes on.
"""
import time

import numpy as np

from . import features, plotting
from .scan import SCAN
from .scope import time_axis, to_volts


class LiveMaps:
    def __init__(self, channels, strips, baseline_ns, signal_ns, n_points, every=20):
        """channels: all scope channels in the file (e.g. [1, 2, 3, 4]); strips: the ones to map."""
        self.idx = [list(channels).index(c) for c in strips]
        self.strips, self.window = list(strips), (baseline_ns, signal_ns)
        self.n_points, self.every = n_points, every
        self.x, self.y, self.amp = [], [], []
        self.t0 = time.time()

    def __call__(self, i, row, codes, preamble):
        if row["kind"] == SCAN:
            v = to_volts(codes[:, self.idx, :], preamble[self.idx])           # [wf, strip, samples] in V
            t_ns = time_axis(preamble[self.idx[0]], v.shape[-1]) * 1e9
            f = features.pulse_features(v, t_ns, *self.window)
            self.amp.append(np.nanmean(f["amp_fit_mv"], axis=0))              # mean over the waveforms
            self.x.append(row["x_mm"]); self.y.append(row["y_mm"])
        if (i + 1) % self.every == 0 or i + 1 == self.n_points:
            self.draw(i + 1, row)

    def draw(self, done, row):
        from IPython.display import clear_output
        if len(self.amp) < 2:
            return
        clear_output(wait=True)
        hv = f", HV {row['hv_vmon_v']:.1f} V {row['hv_imon_ua']:.3f} uA" if "hv_vmon_v" in row else ""
        print(f"live maps: point {done}/{self.n_points}, {(time.time() - self.t0) / 60:.1f} min{hv}")
        plotting.amplitude_maps(np.array(self.x), np.array(self.y), np.array(self.amp), self.strips)
