"""h5 -> ROOT converter: same waveforms and positions as the .h5 file (skipped without uproot)."""
import numpy as np
import pytest

uproot = pytest.importorskip("uproot")
pytest.importorskip("zstandard")

from laserdaq import storage, to_root


def test_convert_keeps_codes_and_points(tmp_path):
    h5 = tmp_path / "run.h5"
    w = storage.RunWriter(h5, 5, 4, 200, attrs={"channels": [1, 2, 3, 4], "run_type": "xy"})
    rng = np.random.default_rng(0)
    for p in range(3):
        codes = rng.integers(1, 255, (5, 4, 200), dtype=np.uint8)
        pre = np.tile([0, 0, 200, 1, 5e-10, -1e-8, 0, 1e-3, 0, 128], (4, 1)).astype(float)
        w.append(codes, pre, np.arange(5.0), np.zeros((5, 4), np.uint8),
                 {"kind": 0, "x_mm": 156.0 + p, "y_mm": 112.0, "z_mm": 157.07, "t_start_s": p})
    w.close()
    out = to_root.convert(h5, with_features=True)
    with uproot.open(out) as r, storage.h5py.File(h5) as f:
        e = r["Events"].arrays(library="np")
        assert r["Events"].num_entries == 15 and r["Points"].num_entries == 3
        assert (e["RawChannel3"][7] == f["codes"][1, 2, 2]).all()          # point 1, waveform 2, channel 3
        assert np.allclose(e["Channel3"][7], (f["codes"][1, 2, 2] - 128.0) * 1e-3)
        assert e["x_mm"][7] == 157.0 and e["wf"][7] == 2
    with pytest.raises(FileExistsError):
        to_root.convert(h5)
