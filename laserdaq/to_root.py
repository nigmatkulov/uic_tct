"""Convert a run file (.h5) to a ROOT file for analysis in ROOT, RDataFrame or uproot.

The .h5 file stays the master copy; the ROOT file is a derived export. Plain branches only
(no custom classes), so any ROOT version reads it without compiling anything.
Layout follows the tct "Events" model: one entry per acquisition (= one trigger).

    Events  one entry per waveform
        point, wf, kind                    point number, waveform number in the point, 0 scan / 1 reference / 2 pedestal
        x_mm, y_mm, z_mm                   requested stage position
        x_read_mm, y_read_mm, z_read_mm    read-back stage position
        t_s                                Unix time of this waveform
        hv_v, hv_ua                        HV read at this point (NaN without HV)
        flags[n_ch]                        quality bits per channel (storage / scope.code_flags)
        Time[n_samples]                    sample time [ns]
        Channel<c>[n_samples]              voltage [V], NaN for a hole (code 0)
        RawChannel<c>[n_samples]           raw 8-bit (or 16-bit) scope codes, exact
        with features=True: amp_mv[n_ch], baseline_mv[n_ch], noise_mv[n_ch], t_peak_ns[n_ch]
                           (strip channels only, NaN for channel 1; same code as the notebooks)
    Points  one entry per point: all /points columns of the .h5 file
    RunInfo text objects: run and lab config, scope settings, software versions (all .h5 attributes)

Use:  python -m laserdaq.to_root output/2026-12-15/xy_lab/xy_lab.h5            -> xy_lab.root next to it
      python -m laserdaq.to_root FILE.h5 --features
Needs: pip install uproot zstandard     (compression ZSTD level 5, as in tct)
"""
import argparse
import json
from pathlib import Path

import h5py
import numpy as np

from . import features
from .scope import time_axis, to_volts

POINTS_PER_WRITE = 20      # points collected before one write: big enough blocks (TBaskets) in the file


def _text(value):
    """Attribute value as text (arrays as JSON lists)."""
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, np.ndarray):
        return json.dumps(value.tolist())
    return str(value)


def convert(h5_path, root_path=None, with_features=False, baseline_ns=(0, 40), signal_ns=(45, 60)):
    """Write ``root_path`` (default: the .h5 path with .root) and return its path. Never overwrites."""
    import uproot
    h5_path = Path(h5_path)
    root_path = Path(root_path) if root_path else h5_path.with_suffix(".root")
    if root_path.exists():
        raise FileExistsError(f"{root_path} exists: delete it first if you want a new conversion")
    with h5py.File(h5_path, "r") as f, uproot.recreate(root_path, compression=uproot.ZSTD(5)) as out:
        n = int(f.attrs["n_committed"])                       # only the finished points
        channels = [int(c) for c in f.attrs["channels"]]
        n_wf, n_ch, n_s = f["codes"].shape[1:]
        pts = {k: f["points/" + k][:n] for k in f["points"]}
        code_type = f["codes"].dtype

        # --- RunInfo: every attribute of the .h5 file as text
        for key, value in f.attrs.items():
            out[f"RunInfo/{key}"] = _text(value)
        out["RunInfo/source_h5"] = str(h5_path)

        # --- Points: one entry per point
        pts_out = {"point": np.arange(n, dtype=np.int32), **pts}
        out.mktree("Points", {k: v.dtype for k, v in pts_out.items()}, title="one entry per point")
        out["Points"].extend(pts_out)

        # --- Events: one entry per waveform
        types = {"point": np.int32, "wf": np.int16, "kind": np.int8,
                 "x_mm": np.float64, "y_mm": np.float64, "z_mm": np.float64,
                 "x_read_mm": np.float64, "y_read_mm": np.float64, "z_read_mm": np.float64,
                 "t_s": np.float64, "hv_v": np.float32, "hv_ua": np.float32,
                 "flags": np.dtype((np.uint8, (n_ch,))), "Time": np.dtype((np.float32, (n_s,)))}
        for c in channels:
            types[f"Channel{c}"] = np.dtype((np.float32, (n_s,)))
        for c in channels:
            types[f"RawChannel{c}"] = np.dtype((code_type, (n_s,)))
        feat_names = ("amp_mv", "baseline_mv", "noise_mv", "t_peak_ns")
        if with_features:
            for k in feat_names:
                types[k] = np.dtype((np.float32, (n_ch,)))
        out.mktree("Events", types, title="one entry per waveform (acquisition)")

        strips = [i for i, c in enumerate(channels) if c != 1]
        block = []
        for p in range(n):
            codes, pre = f["codes"][p], f["preamble"][p]       # [wf, ch, samples], [ch, 10]
            volts = to_volts(codes, pre).astype(np.float32)
            t_ns = (time_axis(pre[0], n_s) * 1e9).astype(np.float32)
            ev = {"point": np.full(n_wf, p, np.int32), "wf": np.arange(n_wf, dtype=np.int16),
                  "kind": np.full(n_wf, pts["kind"][p], np.int8),
                  **{k: np.full(n_wf, pts[k][p]) for k in ("x_mm", "y_mm", "z_mm", "x_read_mm", "y_read_mm", "z_read_mm")},
                  "t_s": f["wf_time_s"][p], "hv_v": np.full(n_wf, pts["hv_vmon_v"][p], np.float32),
                  "hv_ua": np.full(n_wf, pts["hv_imon_ua"][p], np.float32),
                  "flags": f["flags"][p], "Time": np.tile(t_ns, (n_wf, 1))}
            for i, c in enumerate(channels):
                ev[f"Channel{c}"] = volts[:, i]
                ev[f"RawChannel{c}"] = codes[:, i]
            if with_features:
                feats = features.pulse_features(volts[:, strips].astype(float), t_ns, baseline_ns, signal_ns)
                for k in feat_names:
                    col = np.full((n_wf, n_ch), np.nan, np.float32)
                    col[:, strips] = feats[k]
                    ev[k] = col
            block.append(ev)
            if len(block) == POINTS_PER_WRITE or p == n - 1:
                out["Events"].extend({k: np.concatenate([b[k] for b in block]) for k in types})
                block = []
        if with_features:
            out["RunInfo/feature_windows_ns"] = json.dumps({"baseline": baseline_ns, "signal": signal_ns})
    return root_path


def main():
    ap = argparse.ArgumentParser(description="Convert a laserdaq run file (.h5) to ROOT.")
    ap.add_argument("h5", help="run file, e.g. output/2026-12-15/xy_lab/xy_lab.h5")
    ap.add_argument("-o", "--output", help="ROOT file (default: same name with .root)")
    ap.add_argument("--features", action="store_true", help="also store amp/baseline/noise/t_peak per channel")
    args = ap.parse_args()
    path = convert(args.h5, args.output, args.features)
    print("wrote", path)


if __name__ == "__main__":
    main()
