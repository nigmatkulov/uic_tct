"""The measurement loop: move -> check HV -> take 50 waveforms -> write -> next point.

A run is a list of points. Each point is a tuple (kind, x_mm, y_mm, z_mm) with
kind 0 = scan point, 1 = reference point (revisited to watch for drift), 2 = pedestal.
The helpers below build the usual lists; you can also write the list by hand.
"""

import platform
import subprocess
import time
from pathlib import Path

import numpy as np

from . import __version__, config, laser as laser_mod, scope as scope_mod
from .storage import RunWriter

SCAN, REFERENCE, PEDESTAL = 0, 1, 2


# -- point lists ---------------------------------------------------------------
def steps(start, stop, step):
    """Inclusive list start, start+step, ..., stop (rounded to 1 nm to avoid 0.30000000004)."""
    n = int(round((stop - start) / step))
    return [round(start + i * step, 6) for i in range(n + 1)]


def xy_points(xs, ys, z, reference=None, every_rows=0):
    """Rows along X, one row per Y value, alternate direction (serpentine) to save time.

    If ``reference`` = (x, y) is given, that point is measured before the first row and
    again after every ``every_rows`` rows (drift check).
    """
    pts = []
    ref = [(REFERENCE, reference[0], reference[1], z)] if reference else []
    pts += ref
    for row, y in enumerate(ys):
        row_xs = xs if row % 2 == 0 else xs[::-1]
        pts += [(SCAN, x, y, z) for x in row_xs]
        if ref and every_rows and (row + 1) % every_rows == 0:
            pts += ref
    if ref and pts[-1] != ref[0]:
        pts += ref
    return pts


def focus_points(profile_axis, values, fixed, zs):
    """Profile across a strip edge (along X or Y) repeated at several Z values."""
    pts = []
    for z in zs:
        for v in values:
            x, y = (v, fixed) if profile_axis == "x" else (fixed, v)
            pts.append((SCAN, x, y, z))
    return pts


def pedestal_points(x, y, z, n_points=10):
    """Same position repeated: beam BLOCKED, laser still firing so the scope triggers."""
    return [(PEDESTAL, x, y, z)] * n_points


# -- run metadata ----------------------------------------------------------------
def software_info():
    """Code version, git commit and whether there were uncommitted changes."""
    here = Path(__file__).resolve().parent
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=here, capture_output=True,
                                  text=True, timeout=5).stdout.strip()
        except Exception:
            return ""
    import h5py
    return {"laserdaq_version": __version__, "git_commit": git("rev-parse", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain")), "python": platform.python_version(),
            "numpy": np.__version__, "h5py": h5py.__version__}


class Rig:
    """The instruments together. ``hv`` and ``laser`` may be None (not monitored).
    The laser is only READ (laser.Laser): its settings are checked against the run's preset."""

    def __init__(self, scope, stages, hv=None, laser=None):
        self.scope, self.stages, self.hv, self.laser = scope, stages, hv, laser
        self.closed = False

    def close(self):
        """Close everything; one failure does not stop the others from closing.

        Safe to call twice: the second call does nothing (the connect cells
        close an old rig that may already be closed).
        """
        if self.closed:
            return
        self.closed = True
        for thing in (self.scope, self.stages, self.hv, self.laser):
            if thing is not None:
                try:
                    thing.close()
                except Exception as error:
                    print(f"could not close {type(thing).__name__}: {error}")


def check_laser(rig, run_cfg, lab_cfg):
    """READ the laser and compare it with the run's preset; returns attributes for the data file.

    The preset is ``[laser] preset`` of the run file, or "default". Refuses (RuntimeError) if the
    preset does not exist, if the laser differs from it, or if the emission is off.
    Without a laser in the rig: nothing is checked, the typed [laser] values are stored as before.
    """
    if rig.laser is None:
        return {}
    name = run_cfg.get("laser", {}).get("preset", "default")
    presets_file = lab_cfg.get("laser", {}).get("presets_file", "configs/laser_presets.toml")
    presets = laser_mod.load_presets(presets_file)
    if name not in presets:
        raise RuntimeError(f"no laser preset {name!r} in {presets_file}: set the laser in the laser panel "
                           f"(05b) and save it there as preset {name!r}")
    st = rig.laser.state()
    problems = laser_mod.compare_preset(rig.laser.settings(st), presets[name])
    if not st["emission"]:
        problems.append("laser emission is OFF")
    if problems:
        raise RuntimeError(f"laser differs from preset {name!r}:\n  " + "\n  ".join(problems) +
                           "\nLoad the preset in the laser panel (05b), switch the emission on, press Disconnect.")
    return {"laser_preset": name, "laser_preset_values": str(presets[name]), "laser_state": str(st),
            "laser_info": rig.laser.info()}


def start_run(rig, run_path, lab_file, run_file, resume=False):
    """Check the scope (and laser) settings, then create (or reopen) the run file.

    Returns (writer, run_cfg). Refuses to start if the scope settings differ from
    [scope.expected] in the run file, or the laser differs from its preset (check_laser).
    """
    run_cfg, run_text, run_hash = config.load(run_file)
    lab_cfg, lab_text, lab_hash = config.load(lab_file)
    sc = config.require(run_cfg, "scope")
    # every later move must stay on the read-out strips: [scan] region_mm of the run file
    rig.stages.region = run_cfg.get("scan", {}).get("region_mm")
    if rig.stages.region is None:
        print("WARNING: the run file has no [scan] region_mm: only the lab limits are checked")
    observed = rig.scope.read_settings()
    problems = scope_mod.compare_settings(observed, sc["expected"])
    if problems:
        raise RuntimeError("scope settings differ from the run config:\n  " +
                           "\n  ".join(problems))
    laser_attrs = check_laser(rig, run_cfg, lab_cfg)
    transfer = rig.scope.setup_transfer(fmt=sc["format"], points_mode=sc["points_mode"],
                                        points=sc["points"])
    n_wf = config.require(run_cfg, "run", "n_waveforms")
    if resume:
        writer = RunWriter(run_path, 0, 0, 0, resume=True)
        for key, value in (("run_config_sha256", run_hash), ("lab_config_sha256", lab_hash),
                           ("scope_settings", str(observed))):
            if writer.f.attrs[key] != value:
                writer.close()
                raise RuntimeError(f"{key} changed since the run started: will not resume")
        return writer, run_cfg
    # one test acquisition tells us the number of samples and the real sample spacing
    codes, preamble, _ = rig.scope.acquire(1)
    srate = float(observed.get("sample_rate") or "nan")
    # > 1 means the stored points are closer than the real ADC samples (interpolated record)
    points_per_adc_sample = 1.0 / (preamble[0][4] * srate) if srate > 0 else float("nan")
    attrs = {"run_config": run_text, "run_config_sha256": run_hash,
             "lab_config": lab_text, "lab_config_sha256": lab_hash,
             "scope_settings": str(observed), "scope_transfer": str(transfer),
             "points_per_adc_sample": points_per_adc_sample, "start_time_s": time.time(),
             "approach": f"x and y from below, overshoot "
                         f"{rig.stages.cfg['approach_overshoot_mm']} mm",
             "channels": list(rig.scope.channels), **software_info()}
    for key, value in run_cfg.get("run", {}).items():
        attrs["run_" + key] = value
    for key, value in run_cfg.get("laser", {}).items():
        attrs["laser_" + key] = value
    attrs.update(laser_attrs)                # read from the laser (overrides nothing typed by hand)
    writer = RunWriter(run_path, n_wf, codes.shape[1], codes.shape[2], codes.dtype, attrs)
    return writer, run_cfg


def take_points(rig, writer, points, progress=True, stop_after=None, on_point=None):
    """Measure every point not yet in the file. Safe to call again after a crash.

    On Ctrl-C or any error the stages are stopped and the error is shown; points
    already written stay in the file.
    ``stop_after`` (test T7 only): behave as if Ctrl-C was pressed after this many new points.
    ``on_point(i, row, codes, preamble)``: called after every stored point (live plots). An error
    in it is printed and does not stop the run.
    """
    n_wf = int(writer.f.attrs["n_wf"])   # waveforms per point, fixed when the file was made
    first = writer.n_committed
    if first:  # resuming: the stored points must be the start of this point list
        stored = writer.f["points"]
        old = np.column_stack([stored[k][:first] for k in ("kind", "x_mm", "y_mm", "z_mm")])
        if len(points) < first or not np.allclose(old, np.array(points[:first], float)):
            raise RuntimeError("point list differs from the points already in the file")
    for point in points[first:]:          # refuse the whole list before the first move
        rig.stages.check_target(point[1:])
    previous = None
    t0 = time.time()
    try:
        for i in range(first, len(points)):
            kind, x, y, z = points[i]
            row = {"kind": kind, "x_mm": x, "y_mm": y, "z_mm": z, "t_start_s": time.time()}
            row["x_read_mm"], row["y_read_mm"], row["z_read_mm"] = rig.stages.move_to(x, y, z)
            if rig.hv is not None:
                hv = rig.hv.read()
                problems = rig.hv.check(hv)
                if problems:
                    raise RuntimeError("HV problem: " + "; ".join(problems))
                row.update(hv_vset_v=hv["vset_v"], hv_vmon_v=hv["vmon_v"],
                           hv_imon_ua=hv["imon_ua"], hv_stat=hv["stat"])
            codes, preamble, wf_time = rig.scope.acquire(n_wf)
            flags = scope_mod.code_flags(codes, previous)
            previous = codes[-1]
            row["t_end_s"] = time.time()
            writer.append(codes, preamble, wf_time, flags, row)
            if on_point is not None:
                try:
                    on_point(i, row, codes, preamble)
                except Exception as error:            # a plotting problem must not stop the scan
                    print(f"\non_point failed at point {i + 1}: {error}")
            if stop_after is not None and i + 1 - first >= stop_after and i + 1 < len(points):
                raise KeyboardInterrupt(f"planned stop after {stop_after} points (test T7)")
            if progress:
                done = i + 1 - first
                left = (time.time() - t0) / done * (len(points) - i - 1)
                hv_text = (f"  HV {row['hv_vmon_v']:.1f} V  {row['hv_imon_ua']:.3f} uA"
                           if rig.hv is not None else "")   # live HV monitor (no second program needed)
                print(f"\rpoint {i + 1}/{len(points)}  ~{left / 60:.1f} min left{hv_text}   ",
                      end="", flush=True)
    except BaseException:
        # stop moving at once. HV is left as it is: the operator decides what to do with it.
        # close() restarts the scope (:RUN).
        rig.stages.stop()
        raise
    writer.set_attr("end_time_s", time.time())
    if progress:
        print("\nrun finished:", writer.path)
