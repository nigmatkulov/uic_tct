"""Pulse features: the ONE place where baseline, amplitude, timing ... are defined.

Every analysis notebook uses ``pulse_features``. Change a definition here and it changes
everywhere. All functions work on many waveforms at once (NumPy arrays, no Python loops).

Input: voltages ``v`` with shape [..., n_samples] in volts and the common time axis
``t_ns`` [n_samples] in nanoseconds. The sensor pulses are NEGATIVE, so we first flip
them (``polarity=-1``) and then always look for a positive peak.

Definitions (windows are given in ns, never as a fraction of the record):
    baseline   mean of the samples in ``baseline_ns`` (before the pulse)
    noise      standard deviation in the same window
    amp        largest baseline-subtracted sample inside ``signal_ns``
    amp_fit    top of a parabola through the peak sample and its neighbours (less biased
               by noise than the single largest sample)
    t_peak     time of the largest sample
    t_cfd      time where the rising edge crosses ``cfd`` x amp, found by walking
               BACKWARD from the peak (forward search can pick up an earlier noise spike),
               with straight-line interpolation between the two samples around the crossing.
               Options (review 2026-12-15: at 0.5 ns sampling the pulse edge has only 2-3 samples,
               so the plain method depends on where the samples fall):
               cfd_level="amp_fit"  level = cfd x amp_fit (parabola peak) instead of the largest sample
               upsample=N           search the crossing on a band-limited (polyphase FIR, sin(x)/x-like)
                                    copy of the waveform with N x finer samples
               fixed_level_mv=L     a fixed threshold L (mV) instead of a fraction (laser sync: its
                                    overshoot changes the "amplitude" but not the edge)
    slope      dV/dt at the CFD crossing (mV/ns); expected jitter = noise / slope
    rise       10% -> 90% rise time, both crossings found backward from the peak
    area       integral of the pulse over ``signal_ns`` (mV ns); charge = area / 50 Ohm
               (1 mV ns / 50 Ohm = 20 fC). No amplifier: strips go straight to 50 Ohm inputs.
"""

import numpy as np


def _window(t_ns, window):
    lo, hi = window
    idx = np.flatnonzero((t_ns >= lo) & (t_ns <= hi))
    if idx.size < 3:
        raise ValueError(f"window {window} ns contains fewer than 3 samples")
    return idx[0], idx[-1] + 1


def _crossing_before_peak(v, ipk, level, start):
    """Time index (fractional) where v rises through ``level``, searching back from ipk.

    v: [N, S]; ipk, level: [N]; start: first sample allowed.  NaN if not found.
    """
    n, s = v.shape
    idx = np.arange(s)
    below = (v < level[:, None]) & (idx[None, :] < ipk[:, None]) & (idx[None, :] >= start)
    found = below.any(axis=1)
    i = s - 1 - np.argmax(below[:, ::-1], axis=1)       # LAST sample below level
    i = np.clip(i, 0, s - 2)
    rows = np.arange(n)
    v0, v1 = v[rows, i], v[rows, i + 1]
    with np.errstate(invalid="ignore", divide="ignore"):
        frac = (level - v0) / (v1 - v0)
    return np.where(found, i + frac, np.nan), np.where(found, v1 - v0, np.nan)


def _upsampled_crossing(w, ipk, level, s0, s1, up):
    """Fractional sample index (original grid) of the crossing of ``level``, searched on an
    ``up`` x upsampled copy of w (scipy.signal.resample_poly: low-pass FIR, no time shift).

    Only the region s0 - 8 .. s1 + 8 is upsampled (enough for the filter); the search starts
    from the upsampled peak near ``ipk`` and walks backward, as on the original grid.
    """
    from scipy.signal import resample_poly
    lo, hi = max(s0 - 8, 0), min(s1 + 8, w.shape[1])
    seg = np.nan_to_num(w[:, lo:hi])
    wu = resample_poly(seg, up, 1, axis=1)                   # sample k <-> original index lo + k/up
    a, b = (ipk - lo - 1) * up, (ipk - lo + 1) * up + 1       # the true peak is within +-1 sample
    rows = np.arange(w.shape[0])
    k = np.arange(wu.shape[1])
    win = (k[None, :] >= np.clip(a, 0, None)[:, None]) & (k[None, :] < b[:, None])
    kpk = np.argmax(np.where(win, wu, -np.inf), axis=1)
    i_u, _ = _crossing_before_peak(wu, kpk, level, max(s0 - lo, 0) * up)
    return lo + i_u / up


def pulse_features(v, t_ns, baseline_ns, signal_ns, polarity=-1, cfd=0.5, fit_half=2,
                   cfd_level="amp", upsample=1, fixed_level_mv=None):
    """Return a dict of feature arrays, each with shape v.shape[:-1].

    v           voltages [..., n_samples] in V (NaN allowed for holes)
    t_ns        sample times [n_samples] in ns (equal spacing)
    baseline_ns (start, stop) of the pulse-free window before the signal
    signal_ns   (start, stop) where the pulse is expected
    polarity    -1 for negative pulses (our strips), +1 for positive (laser sync)
    cfd         constant fraction for the timing (0.5 = 50%)
    fit_half    the parabola uses the peak sample +- fit_half samples
    cfd_level   "amp" (largest sample, default) or "amp_fit": amplitude used for the CFD level
    upsample    1 = plain linear interpolation; N > 1 = find the crossing on an N x upsampled copy
    fixed_level_mv  if given: fixed threshold in mV for t_cfd (cfd and cfd_level are then unused)
    """
    shape = v.shape[:-1]
    w = polarity * np.asarray(v, dtype=float).reshape(-1, v.shape[-1]) * 1e3  # mV, positive
    dt = float(t_ns[1] - t_ns[0])
    b0, b1 = _window(t_ns, baseline_ns)
    s0, s1 = _window(t_ns, signal_ns)
    base = np.nanmean(w[:, b0:b1], axis=1)
    noise = np.nanstd(w[:, b0:b1], axis=1, ddof=1)
    w = w - base[:, None]
    rows = np.arange(w.shape[0])

    seg = np.nan_to_num(w[:, s0:s1], nan=-np.inf)
    ipk = s0 + np.argmax(seg, axis=1)
    amp = w[rows, ipk]

    # parabola y = a k^2 + b k + c through k = -fit_half..fit_half (least squares)
    k = np.arange(-fit_half, fit_half + 1)
    cols = np.clip(ipk[:, None] + k[None, :], 0, w.shape[1] - 1)
    edge = (ipk < fit_half) | (ipk > w.shape[1] - 1 - fit_half)  # no fit at the record edge
    a, b, c = np.linalg.lstsq(np.vander(k, 3), w[rows[:, None], cols].T, rcond=None)[0]
    with np.errstate(invalid="ignore", divide="ignore"):
        top = -b / (2 * a)
        good = (a < 0) & (np.abs(top) <= fit_half) & ~edge
        amp_fit = np.where(good, c - b * b / (4 * a), amp)

    if fixed_level_mv is not None:
        level = np.full(amp.shape, float(fixed_level_mv))
    else:
        level = cfd * (amp_fit if cfd_level == "amp_fit" else amp)
    i_cfd, step = _crossing_before_peak(w, ipk, level, s0)
    t_cfd = t_ns[0] + i_cfd * dt
    if upsample > 1:
        t_cfd = _upsampled_crossing(w, ipk, level, s0, s1, int(upsample)) * dt + t_ns[0]
    i10, _ = _crossing_before_peak(w, ipk, 0.1 * amp, s0)
    i90, _ = _crossing_before_peak(w, ipk, 0.9 * amp, s0)
    out = {"baseline_mv": polarity * base, "noise_mv": noise, "amp_mv": amp,
           "amp_fit_mv": amp_fit, "t_peak_ns": t_ns[ipk],
           "t_cfd_ns": t_cfd, "slope_mv_ns": step / dt,
           "rise_ns": (i90 - i10) * dt,
           "area_mv_ns": np.sum(w[:, s0:s1], axis=1) * dt}  # NaN if a hole is inside
    out["charge_fc"] = out["area_mv_ns"] / 50.0 * 1e3  # 1 mV*ns / 1 Ohm = 1 pC = 1000 fC
    return {key: val.reshape(shape) for key, val in out.items()}
