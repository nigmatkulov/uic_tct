"""Kill the writer with SIGKILL in the middle of a run, then check the file and resume.

This checks the promise in storage.py: a process crash loses at most the point being
written, and the file can be resumed. (A power cut is NOT tested and not promised.)
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from laserdaq import scan
from laserdaq.storage import read_run

ROOT = Path(__file__).resolve().parent.parent
WRITER = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from laserdaq import config, fake, scan
lab, run = config.load({str(ROOT / 'configs/lab.toml')!r})[0], config.load({str(ROOT / 'configs/runs/xy_example.toml')!r})[0]
lab["stages"]["settle_s"] = {{"x": 0, "y": 0, "z": 0}}
rig = fake.fake_rig(lab, run)
pts = scan.xy_points(scan.steps(150, 160, 0.05), [115.0], 145.0)
w, _ = scan.start_run(rig, sys.argv[1], {str(ROOT / 'configs/lab.toml')!r}, {str(ROOT / 'configs/runs/xy_example.toml')!r})
scan.take_points(rig, w, pts, progress=False)
"""


@pytest.mark.skipif(os.name != "posix", reason="needs SIGKILL")
@pytest.mark.parametrize("delay_s", [1.2, 1.6, 2.0])
def test_kill_then_read_and_resume(tmp_path, delay_s):
    path = tmp_path / "crash.h5"
    proc = subprocess.Popen([sys.executable, "-c", WRITER, str(path)])
    time.sleep(delay_s)
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    if not path.exists():
        pytest.skip("killed before the file was created")
    r = read_run(path)                           # must open after a hard kill
    n = r["n_points"]
    print("points committed before the kill:", n)
    assert r["codes"].shape[0] == n and len(r["points"]["x_mm"]) == n
    from laserdaq import config, fake
    lab, run = config.load(ROOT / "configs/lab.toml")[0], config.load(ROOT / "configs/runs/xy_example.toml")[0]
    lab["stages"]["settle_s"] = {"x": 0, "y": 0, "z": 0}
    rig = fake.fake_rig(lab, run)
    pts = scan.xy_points(scan.steps(150, 160, 0.05), [115.0], 145.0)
    w, _ = scan.start_run(rig, path, ROOT / "configs/lab.toml", ROOT / "configs/runs/xy_example.toml",
                          resume=True)
    scan.take_points(rig, w, pts, progress=False)
    w.close()
    assert read_run(path)["n_points"] == len(pts)
