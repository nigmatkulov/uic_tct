"""Analysis helpers used by the notebooks in notebooks/analysis/ (see docs/ANALYSIS_PLAN.md).

Kept small on purpose: each function does one physics step and says how in its docstring.
"""

import json
from pathlib import Path

import h5py
import numpy as np
from scipy.optimize import curve_fit
from scipy.special import erf

from . import features
from .scope import time_axis, to_volts
from .storage import read_run


# -- A1: feature table -----------------------------------------------------------
DEFAULT_TIMING = {"cfd_level": "amp", "upsample": 1, "sync_level_mv": None}   # the original method


def features_path(out_dir, cfd=0.5, timing=None):
    """File name of the feature table: features.h5 for the original method, otherwise a name that
    contains the options, so tables made with different timing settings live side by side."""
    t = {**DEFAULT_TIMING, **(timing or {})}
    if cfd == 0.5 and t == DEFAULT_TIMING:
        return Path(out_dir) / "features.h5"
    sync = "frac" if t["sync_level_mv"] is None else f"{t['sync_level_mv']:g}mV"
    return Path(out_dir) / f"features_cfd{cfd:g}_{t['cfd_level']}_up{t['upsample']}_sync{sync}.h5"


def feature_table(run_path, out_path, strip_windows, sync_windows=None, cfd=0.5, timing=None):
    """Compute pulse features for every waveform of a run and save them to ``out_path``.

    strip_windows : dict(baseline_ns=(a, b), signal_ns=(c, d)) for the strips (negative pulses)
    sync_windows  : same for channel 1 (laser sync, positive edge); None = skip channel 1
    Returns a dict {feature: array [point, waveform, channel]} plus "points" and "channels".
    One point at a time is converted, so long runs do not fill the memory.
    timing : dict, see DEFAULT_TIMING: cfd_level ("amp" or "amp_fit"), upsample (1 = none),
             sync_level_mv (fixed threshold for channel 1 in mV; None = cfd fraction)
    """
    timing = {**DEFAULT_TIMING, **(timing or {})}
    run = read_run(run_path, load_codes=False)
    channels = list(run["attrs"]["channels"])
    table = {}
    with h5py.File(run_path, "r") as f:
        for p in range(run["n_points"]):
            v = to_volts(f["codes"][p], run["preamble"][p])          # [wf, ch, samples]
            t_ns = time_axis(run["preamble"][p][0], v.shape[-1]) * 1e9
            per_ch = []
            for i, ch in enumerate(channels):
                if ch == 1 and sync_windows is None:
                    per_ch.append(None)
                    continue
                w, pol = (sync_windows, +1) if ch == 1 else (strip_windows, -1)
                fixed = timing["sync_level_mv"] if ch == 1 else None
                per_ch.append(features.pulse_features(v[:, i], t_ns, w["baseline_ns"],
                                                      w["signal_ns"], polarity=pol, cfd=cfd,
                                                      cfd_level=timing["cfd_level"],
                                                      upsample=timing["upsample"],
                                                      fixed_level_mv=fixed))
            keys = next(x for x in per_ch if x is not None).keys()
            n_wf = v.shape[0]
            for k in keys:
                col = [x[k] if x is not None else np.full(n_wf, np.nan) for x in per_ch]
                table.setdefault(k, []).append(np.stack(col, axis=-1))
    table = {k: np.array(v) for k, v in table.items()}
    table["flags"] = run["flags"]
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(out_path, "w-") as out:  # never overwrite
        for k, v in table.items():
            out[k] = v
        for k, v in run["points"].items():
            out["points/" + k] = v
        out.attrs["source_run"] = str(run_path)
        out.attrs["channels"] = channels
        out.attrs["settings"] = json.dumps({"strip": strip_windows, "sync": sync_windows,
                                            "cfd": cfd, "timing": timing})
    table["points"], table["channels"] = run["points"], channels
    return table


def results_dir(run_path):
    """Folder for the results of one run: output/analysis/<date folder>/<run name>.

    The date folder is kept so two runs with the same name (for example T6_edge_scan of
    2026-12-15 and of 2026-12-15-fine) never share (and re-use) each other's results.
    """
    parts = list(Path(run_path).with_suffix("").parts)
    if "output" in parts:                       # output/<date>/<run>/<run>.h5 -> <date>/<run>/<run>
        parts = parts[parts.index("output") + 1:]
    if len(parts) >= 2 and parts[-1] == parts[-2]:
        parts = parts[:-1]                      # <date>/<run>/<run> -> <date>/<run>
    return Path("output/analysis", *parts)


def load_table(path, run_path=None, cfd=None, timing=None):
    """Read a feature table written by ``feature_table``.

    With ``run_path`` given, refuse a table that was made from another run file.
    With ``cfd`` given, refuse a table made with another CFD fraction.
    """
    with h5py.File(path, "r") as f:
        if run_path is not None and Path(f.attrs["source_run"]) != Path(run_path):
            raise ValueError(f"{path} was made from {f.attrs['source_run']}, not {run_path}: "
                             "delete it or check RUN_FILE")
        made_cfd = json.loads(f.attrs["settings"]).get("cfd")
        if cfd is not None and made_cfd != cfd:
            raise ValueError(f"{path} was made with CFD = {made_cfd}, not {cfd}: delete it "
                             "so it is rebuilt with the new fraction")
        made_timing = {**DEFAULT_TIMING, **json.loads(f.attrs["settings"]).get("timing", {})}
        if timing is not None and made_timing != {**DEFAULT_TIMING, **timing}:
            raise ValueError(f"{path} was made with timing {made_timing}, not {timing}: delete it")
        t = {k: f[k][()] for k in f if k != "points"}
        t["points"] = {k: f["points/" + k][()] for k in f["points"]}
        t["channels"] = list(f.attrs["channels"])
        t["settings"] = json.loads(f.attrs["settings"])
    return t


# -- sampling phase -----------------------------------------------------------------
def sync_phase(t_sync_ns, run_path, sync_channel=1):
    """Where the sync (Ch1) crossing falls between two samples: 0 .. 1 (fraction of a sample).

    t_sync_ns : [point, waveform] CFD/threshold time of the sync channel (ns, scope time axis)
    The time axis of each point comes from its preamble (time of sample 0 and sample spacing).
    """
    run = read_run(run_path, load_codes=False)
    k = list(run["attrs"]["channels"]).index(sync_channel)
    pre = run["preamble"][:, k]                                       # [point, 10]
    dt = 1e9 * pre[:, 4]
    t0 = np.array([1e9 * time_axis(p, 1)[0] for p in pre])
    return ((np.asarray(t_sync_ns) - t0[:, None]) / dt[:, None]) % 1.0


def phase_table(phase, d, n_bins=20, min_n=20):
    """Median of d in ``n_bins`` equal bins of the phase (0..1): a correction table.

    Review 2026-12-15 / A5 1c: strip - Ch1 jumps by about one sample depending on the phase of
    the Ch1 edge (each channel at its own phase). d should be per-point centred (no position
    effect). Bins with fewer than ``min_n`` values get the overall median.
    Returns (edges [n_bins + 1], table [n_bins]).
    """
    phase, d = np.ravel(phase), np.ravel(d)
    ok = np.isfinite(phase) & np.isfinite(d)
    phase, d = phase[ok], d[ok]
    edges = np.linspace(0, 1, n_bins + 1)
    b = np.clip(np.digitize(phase, edges[1:-1]), 0, n_bins - 1)
    table = np.array([np.median(d[b == i]) if (b == i).sum() >= min_n else np.nan for i in range(n_bins)])
    table[~np.isfinite(table)] = np.median(d) if d.size else 0.0
    return edges, table


def phase_lookup(phase, edges, table):
    """Correction for every phase value (same shape as phase); NaN phase -> 0."""
    phase = np.asarray(phase, float)
    b = np.clip(np.digitize(np.nan_to_num(phase), edges[1:-1]), 0, len(table) - 1)
    return np.where(np.isfinite(phase), table[b], 0.0)


# -- statistics -------------------------------------------------------------------
def core_sigma(x, n_sigma=2.0, iterations=10):
    """Robust width: repeat (mean, std) using only values within +-n_sigma of the mean.

    A few wrong timestamps then do not dominate the width. Returns (mean, sigma, sigma_err,
    n_used); sigma_err = sigma / sqrt(2 (n - 1)) (Gaussian approximation).
    The +-2 sigma cut removes ~5% of a true Gaussian, so sigma is ~12% too small; we
    correct for it with the factor 1/0.8796 (the std of a Gaussian truncated at +-2 sigma).
    """
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if x.size < 5:
        return np.nan, np.nan, np.nan, x.size
    mean, sig = np.median(x), np.std(x)
    for _ in range(iterations):
        sel = x[np.abs(x - mean) < n_sigma * sig]
        if sel.size < 5:
            break
        mean, sig = sel.mean(), sel.std(ddof=1) / _truncated_std(n_sigma)
    n = sel.size
    return mean, sig, sig / np.sqrt(2 * (n - 1)), n


def _truncated_std(k):
    """Standard deviation of a unit Gaussian truncated to [-k, k]."""
    from scipy.stats import truncnorm
    return truncnorm(-k, k).std()


def three_way(s12, s13, s23):
    """Split the widths of three differences into the three single-channel widths.

    s12^2 = s1^2 + s2^2, s13^2 = s1^2 + s3^2, s23^2 = s2^2 + s3^2 (uncorrelated channels).
    Returns (s1, s2, s3); NaN where the square would be negative (inconsistent input).
    """
    a, b, c = s12 ** 2, s13 ** 2, s23 ** 2
    sq = np.array([(a + b - c) / 2, (a + c - b) / 2, (b + c - a) / 2])
    return tuple(np.where(sq >= 0, np.sqrt(np.abs(sq)), np.nan))


# -- A3: edge / focus ----------------------------------------------------------------
def edge_model(u, amp, u0, sigma, base):
    """Signal of a Gaussian spot moving across a sharp edge (an error function)."""
    return base + amp / 2 * (1 + erf((u - u0) / (np.sqrt(2) * sigma)))


def fit_edge(u, y, y_err=None):
    """Fit ``edge_model``; returns (params, errors) with params = amp, u0, sigma, base.

    A negative amp means the signal drops across the edge. sigma is the spot size.
    """
    u, y = np.asarray(u, float), np.asarray(y, float)
    start = [y[-1] - y[0], u[np.argmax(np.abs(np.gradient(y)))], (u[-1] - u[0]) / 10, y[0]]
    p, cov = curve_fit(edge_model, u, y, p0=start, sigma=y_err, absolute_sigma=y_err is not None)
    p[2] = abs(p[2])
    return p, np.sqrt(np.diag(cov))


def dip_model(u, base, slope, depth, u0, sigma, width):
    """Signal of a Gaussian spot (sigma) moving across a metal strip of known ``width``.

    The metal blocks the light: the signal (a straight line base + slope*(u-u0) around the
    strip) is reduced by ``depth`` (0..1) times the part of the spot that falls on the metal.
    """
    s2 = np.sqrt(2) * sigma
    on_metal = 0.5 * (erf((u - u0 + width / 2) / s2) - erf((u - u0 - width / 2) / s2))
    return (base + slope * (u - u0)) * (1 - depth * on_metal)


def fit_dip(u, y, width, y_err=None):
    """Fit ``dip_model`` with the metal width fixed. Returns (params, errors) with
    params = base, slope, depth, u0, sigma (same units as u). sigma is the spot size."""
    u, y = np.asarray(u, float), np.asarray(y, float)
    k = int(np.argmin(y))
    start = [np.median(y), 0.0, min(0.9, max(0.1, 1 - y[k] / np.median(y))), u[k], width / 4]
    lo = [-np.inf, -np.inf, 0.0, u.min(), width / 100]
    hi = [np.inf, np.inf, 1.0, u.max(), 5 * width]
    p, cov = curve_fit(lambda uu, *q: dip_model(uu, *q, width), u, y, p0=start, bounds=(lo, hi),
                       sigma=y_err, absolute_sigma=y_err is not None)
    return p, np.sqrt(np.diag(cov))


def focus_model(z, sigma0, z0, z_r):
    """Spot size of a focused beam: sigma0 at the focus z0, growing by sqrt(2) at z0 +- z_r."""
    return sigma0 * np.sqrt(1 + ((z - z0) / z_r) ** 2)


def fit_focus(z, sigma, sigma_err=None):
    """Fit ``focus_model`` to sigma(Z). Returns (params, errors) with params = sigma0, z0, z_r."""
    z, sigma = np.asarray(z, float), np.asarray(sigma, float)
    k = int(np.argmin(sigma))
    start = [sigma[k], z[k], (z.max() - z.min()) / 4]
    p, cov = curve_fit(focus_model, z, sigma, p0=start, sigma=sigma_err,
                       absolute_sigma=sigma_err is not None)
    p[2] = abs(p[2])
    return p, np.sqrt(np.diag(cov))


# -- A4/A5: sharing and position ----------------------------------------------------
def sharing_fraction(amp_left, amp_right):
    """f = A_left / (A_left + A_right): 1 under the left strip, 0 under the right one."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return amp_left / (amp_left + amp_right)


def crossing(u, a_left, a_right, level=0.5, min_total=0.5):
    """Position u where the sharing fraction A_left / (A_left + A_right) crosses ``level``.

    Only the part between the maxima of the two strips is used (there f falls from ~1 to ~0),
    and only points where A_left + A_right is above ``min_total`` x its maximum: under a metal
    strip both amplitudes are small and f is noise, which would give false crossings.
    The crossing is a straight-line interpolation between the two points around it. nan if none.
    """
    u, a_left, a_right = (np.asarray(v, float) for v in (u, a_left, a_right))
    order = np.argsort(u)
    u, a_left, a_right = u[order], a_left[order], a_right[order]
    i, j = sorted((int(np.nanargmax(a_left)), int(np.nanargmax(a_right))))
    total = a_left + a_right
    keep = np.arange(i, j + 1)
    keep = keep[total[keep] > min_total * np.nanmax(total[keep])]      # no metal shadow
    u, a_left, a_right = u[keep], a_left[keep], a_right[keep]
    f = sharing_fraction(a_left, a_right) - level
    k = np.flatnonzero((f[:-1] * f[1:] <= 0) & (f[:-1] != f[1:]))   # sign change (or exactly 0.5)
    if k.size == 0:
        return np.nan
    # noise can make f cross the level more than once close to it: take the mean of the crossings
    return float(np.mean(u[k] + (u[k + 1] - u[k]) * f[k] / (f[k] - f[k + 1])))


def calibrate_position(f, pos, degree=3):
    """Fit stage position as a polynomial of the sharing fraction (one gap at a time).

    Returns a function f -> position. Use it on OTHER rows than the ones it was fitted on.
    """
    good = np.isfinite(f) & np.isfinite(pos)
    coef = np.polyfit(f[good], pos[good], degree)
    return np.poly1d(coef)
