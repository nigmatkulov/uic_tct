"""One HDF5 file per run, written point by point.

File layout (all arrays grow by one entry per point):

    /codes      [n_points, n_wf, n_ch, n_samples]  uint8 or uint16 scope codes (raw data)
    /preamble   [n_points, n_ch, 10]               scale of each channel (scope.PREAMBLE_FIELDS)
    /wf_time_s  [n_points, n_wf]                   Unix time of each acquisition
    /flags      [n_points, n_wf, n_ch]             quality bits (scope.code_flags)
    /points/<column> [n_points]                    one value per point, see POINT_COLUMNS
    attributes  run config text + hash, scope settings, laser, sensor, software versions ...

Commit rule (so that a crash never leaves half a point that looks complete):
    1. write the new point into every array
    2. flush + fsync  (data are on disk)
    3. increase the attribute ``n_committed`` by one, flush + fsync again
Readers and ``resume`` trust only the first ``n_committed`` points.

What this protects: a crash of the Python process loses at most the point being taken.
What it does not: a power cut during a write may still damage the HDF5 file. Keep the
data disk local, and copy the file before trying ``h5clear -s`` on a damaged file.

A file that is being written is locked by HDF5: copy it before opening it elsewhere, or use
``read_live`` (read-only, no locking; the online monitor 03b uses it).
"""

import os

import h5py
import numpy as np

SCHEMA_VERSION = 1

# Per-point columns: name -> (dtype, meaning). Missing values are stored as NaN / -1.
POINT_COLUMNS = {
    "kind": ("i1", "0 = scan, 1 = reference point (drift check), 2 = pedestal"),
    "x_mm": ("f8", "requested X"), "y_mm": ("f8", "requested Y"), "z_mm": ("f8", "requested Z"),
    "x_read_mm": ("f8", "read-back X"), "y_read_mm": ("f8", "read-back Y"),
    "z_read_mm": ("f8", "read-back Z"),
    "t_start_s": ("f8", "Unix time at start of the point"),
    "t_end_s": ("f8", "Unix time at end of the point"),
    "hv_vset_v": ("f8", "HV set voltage"), "hv_vmon_v": ("f8", "HV measured voltage"),
    "hv_imon_ua": ("f8", "HV measured current"), "hv_stat": ("i4", "HV status bits"),
    "temp_c": ("f8", "sensor temperature (NaN until a thermometer exists)"),
}


class RunWriter:
    """Create a NEW run file (never overwrites) or reopen one to resume."""

    def __init__(self, path, n_wf, n_ch, n_samples, dtype=np.uint8, attrs=None, resume=False):
        self.path = str(path)
        if resume:
            self.f = h5py.File(self.path, "r+")
            n = self.n_committed
            for ds in self._arrays():          # drop a half-written last point, if any
                ds.resize(n, axis=0)
            return
        self.f = h5py.File(self.path, "w-")    # "w-" = fail if the file exists
        f = self.f
        f.attrs["schema_version"] = SCHEMA_VERSION
        f.attrs["n_committed"] = 0
        f.attrs["n_wf"] = n_wf
        for key, value in (attrs or {}).items():
            f.attrs[key] = value
        f.create_dataset("codes", (0, n_wf, n_ch, n_samples), dtype=dtype,
                         maxshape=(None, n_wf, n_ch, n_samples),
                         chunks=(1, n_wf, n_ch, n_samples), compression="gzip",
                         compression_opts=1)
        f.create_dataset("preamble", (0, n_ch, 10), "f8", maxshape=(None, n_ch, 10))
        f.create_dataset("wf_time_s", (0, n_wf), "f8", maxshape=(None, n_wf))
        f.create_dataset("flags", (0, n_wf, n_ch), "u1", maxshape=(None, n_wf, n_ch))
        for name, (dt, meaning) in POINT_COLUMNS.items():
            ds = f.create_dataset("points/" + name, (0,), dt, maxshape=(None,))
            ds.attrs["meaning"] = meaning
        self._sync()

    @property
    def n_committed(self):
        return int(self.f.attrs["n_committed"])

    def _arrays(self):
        return [self.f[k] for k in ("codes", "preamble", "wf_time_s", "flags")] + \
               [self.f["points/" + k] for k in POINT_COLUMNS]

    def _sync(self):
        self.f.flush()
        os.fsync(self.f.id.get_vfd_handle())

    def append(self, codes, preamble, wf_time_s, flags, point):
        """Add one point. ``point`` is a dict with (some of) the POINT_COLUMNS keys."""
        n = self.n_committed
        for ds, value in zip(self._arrays()[:4], (codes, preamble, wf_time_s, flags)):
            ds.resize(n + 1, axis=0)
            ds[n] = value
        for name, (dt, _) in POINT_COLUMNS.items():
            ds = self.f["points/" + name]
            ds.resize(n + 1, axis=0)
            ds[n] = point.get(name, -1 if dt.startswith("i") else np.nan)
        self._sync()                           # 1+2: data on disk
        self.f.attrs["n_committed"] = n + 1
        self._sync()                           # 3: now the point counts

    def set_attr(self, key, value):
        self.f.attrs[key] = value
        self._sync()

    def close(self):
        self.f.close()


def read_run(path, load_codes=True):
    """Read a run file. Returns a dict of numpy arrays plus ``attrs`` (a dict).

    Only the committed points are returned. This is the ONLY function analysis code uses
    to open raw data, so the file format can change later in one place.
    """
    with h5py.File(path, "r") as f:
        n = int(f.attrs["n_committed"])
        run = {"attrs": dict(f.attrs), "n_points": n}
        run["points"] = {k: f["points/" + k][:n] for k in f["points"]}
        for k in ("preamble", "wf_time_s", "flags"):
            run[k] = f[k][:n]
        if load_codes:
            run["codes"] = f["codes"][:n]
    return run


def read_live(path, start=0):
    """Read the points committed since ``start`` from a run that may still be RUNNING.

    For the online monitor only. The file is opened read-only and without HDF5 file locking
    (the writer holds the lock), so the running acquisition is not touched. While the
    writer is busy a read can fail: the monitor then simply tries again at the next refresh.
    Returns a dict like ``read_run`` for points start .. n_committed - 1.
    """
    with h5py.File(path, "r", locking=False) as f:
        n = int(f.attrs["n_committed"])
        run = {"attrs": dict(f.attrs), "n_points": n, "start": start}
        run["points"] = {k: f["points/" + k][start:n] for k in f["points"]}
        run["preamble"] = f["preamble"][start:n]
        run["codes"] = f["codes"][start:n]
    return run
