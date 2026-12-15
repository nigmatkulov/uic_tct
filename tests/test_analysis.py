"""Checks of the analysis helpers on numbers with a known answer."""

import numpy as np
import pytest

from laserdaq import analysis


def test_core_sigma_ignores_outliers():
    rng = np.random.default_rng(0)
    x = np.concatenate([rng.normal(0, 1, 20000), rng.uniform(-20, 20, 500)])
    mean, sigma, err, n = analysis.core_sigma(x)
    assert sigma == pytest.approx(1.0, abs=0.03) and abs(mean) < 0.03


def test_three_way():
    s = analysis.three_way(np.hypot(1, 2), np.hypot(1, 3), np.hypot(2, 3))
    assert np.allclose(s, (1, 2, 3))


def test_fit_edge_finds_spot_size():
    rng = np.random.default_rng(1)
    u = np.linspace(-1, 1, 41)
    y = analysis.edge_model(u, 50, 0.1, 0.05, 2) + rng.normal(0, 0.5, u.size)
    p, e = analysis.fit_edge(u, y)
    assert p[2] == pytest.approx(0.05, abs=5 * e[2])


def test_position_calibration_round_trip():
    pos = np.linspace(0, 0.5, 51)
    f = 1 - pos / 0.5
    assert np.allclose(analysis.calibrate_position(f, pos, 1)(f), pos)


def test_fit_dip_recovers_spot_sigma():
    from laserdaq import analysis
    rng = np.random.default_rng(3)
    u = np.arange(156.60, 156.80, 0.005)
    y = analysis.dip_model(u, 19.0, -2.0, 0.85, 156.70, 0.012, 0.050) + rng.normal(0, 0.2, u.size)
    p, e = analysis.fit_dip(u, y, 0.050, np.full(u.size, 0.2))
    assert abs(p[3] - 156.70) < 3 * e[3] + 1e-3
    assert abs(p[4] - 0.012) < 3 * e[4] + 2e-3


def test_results_dir_keeps_date_folder():
    """Two runs with the same name on different dates get different result folders."""
    from laserdaq.analysis import results_dir
    a = results_dir("output/2026-12-15/T6_edge_scan/T6_edge_scan.h5")
    b = results_dir("output/2026-12-15-fine/T6_edge_scan/T6_edge_scan.h5")
    assert a != b
    assert str(b) == "output/analysis/2026-12-15-fine/T6_edge_scan"
    assert str(results_dir("output/fake/line_fake.h5")) == "output/analysis/fake/line_fake"


def test_fit_focus_recovers_waist():
    """fit_focus finds the focus between the Z steps."""
    import numpy as np
    from laserdaq.analysis import fit_focus, focus_model
    z = np.arange(156.57, 157.58, 0.1)
    s = focus_model(z, 3.2, 157.087, 0.16)
    p, e = fit_focus(z, s, np.full(z.size, 0.1))
    assert abs(p[1] - 157.087) < 0.005 and abs(p[0] - 3.2) < 0.1


def test_crossing_finds_equal_sharing():
    """crossing returns the point where two neighbouring strips are equal."""
    import numpy as np
    from laserdaq.analysis import crossing
    u = np.arange(0.0, 0.5, 0.01)
    left = np.clip(1 - (u - 0.1) / 0.3, 0, 1) * 20 + 3      # falls from 0.1 to 0.4
    right = np.clip((u - 0.1) / 0.3, 0, 1) * 20 + 3
    assert abs(crossing(u, left, right) - 0.25) < 1e-6


def test_crossing_ignores_metal_shadow():
    """A metal strip (both amplitudes low) between the maxima must not give a crossing."""
    import numpy as np
    from laserdaq.analysis import crossing
    u = np.arange(0.0, 0.6, 0.01)
    left = np.clip(1 - (u - 0.1) / 0.4, 0, 1) * 20 + 3
    right = np.clip((u - 0.1) / 0.4, 0, 1) * 20 + 3
    left[(u > 0.12) & (u < 0.17)] = 3.0                          # metal of the left strip: no light
    right[(u > 0.12) & (u < 0.17)] = 3.0
    left[:12] = 25.0                                             # left strip maximum before its metal
    assert abs(crossing(u, left, right) - 0.30) < 0.01


def test_load_table_refuses_other_cfd(tmp_path):
    """A cached feature table made with CFD 0.5 must not be reused for CFD 0.3."""
    import h5py, json, pytest
    p = tmp_path / "f.h5"
    with h5py.File(p, "w") as f:
        f.attrs["source_run"] = "run.h5"
        f.attrs["channels"] = [1]
        f.attrs["settings"] = json.dumps({"cfd": 0.5})
        f.create_group("points")
    assert analysis.load_table(p, cfd=0.5)["settings"]["cfd"] == 0.5
    with pytest.raises(ValueError, match="CFD"):
        analysis.load_table(p, cfd=0.3)


def test_phase_table_removes_a_one_sample_jump():
    """dt jumps by 0.5 ns for phases 0.65-0.9 (as Ch3 in A5 1c): the table removes it."""
    rng = np.random.default_rng(3)
    phase = rng.uniform(0, 1, 20000)
    d = rng.normal(0, 0.05, phase.size) - 0.5 * ((phase > 0.65) & (phase < 0.9))
    edges, table = analysis.phase_table(phase[::2], d[::2], n_bins=20)
    corrected = d[1::2] - analysis.phase_lookup(phase[1::2], edges, table)
    assert np.std(d[1::2]) > 0.15 and np.std(corrected) < 0.07
