"""Offline tests with fake instruments. Run:  python -m pytest -q   (takes a few seconds)."""

import numpy as np
import pytest

from laserdaq import config, fake, features, scan, scope
from laserdaq.storage import RunWriter, read_run

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "configs/lab.toml"
RUN = ROOT / "configs/runs/xy_example.toml"


@pytest.fixture
def cfg():
    return config.load(LAB)[0], config.load(RUN)[0]


def test_decode_special_codes():
    codes = np.array([[[0, 1, 128, 255]]], dtype=np.uint8)
    pre = np.zeros((1, 10)); pre[0, 7], pre[0, 8], pre[0, 9] = 0.001, -0.06, 128
    v = scope.to_volts(codes, pre)
    assert np.isnan(v[0, 0, 0])                       # hole
    assert v[0, 0, 2] == pytest.approx(-0.06)         # code = y_reference -> y_origin
    assert scope.code_flags(codes)[0, 0] == 1 | 2 | 4 | 8


def test_time_axis_uses_x_reference():
    pre = [0, 0, 5, 1, 1e-10, 2e-9, 2, 0, 0, 0]
    assert scope.time_axis(pre, 5)[2] == pytest.approx(2e-9)


def test_stale_flag():
    c = np.ones((3, 2, 10), dtype=np.uint8) * 100
    assert np.all(scope.code_flags(c)[1:] & 16)


def test_compare_settings():
    ok = {**scope.REQUIRED_SETTINGS, "a": "2.0E+09", "b": "NORM", "imp": "FIFT", "t": "1E-08"}
    assert scope.compare_settings(ok, {"a": 2e9, "b": "normal", "imp": "FIFTy", "t": 1e-8}) == []
    assert scope.compare_settings(ok, {"t": 5e-9}) != []        # timebase is tiny: still checked
    assert scope.compare_settings({}, {}) != []                 # required settings missing


def test_to_volts_uses_each_points_own_scale():
    codes = np.full((3, 3, 1, 2), 129, dtype=np.uint8)        # 3 points x 3 waveforms
    pre = np.zeros((3, 1, 10)); pre[..., 9] = 128
    pre[:, 0, 7] = [1.0, 2.0, 3.0]                            # point i has scale i+1
    v = scope.to_volts(codes, pre)
    assert np.allclose(v[:, :, 0, 0], [[1] * 3, [2] * 3, [3] * 3])


def test_hv_is_read_only_and_sees_problems(cfg):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    assert rig.hv.check(rig.hv.read()) == []
    rig.hv.port.values.update(IMON=50.0, STAT=0x9)            # ON + over-current alarm
    assert len(rig.hv.check(rig.hv.read())) == 2
    rig.hv.port.values.update(IMON=0.3, STAT=0, VMON=0.0)     # switched off by hand
    assert rig.hv.check(rig.hv.read())
    assert not any(c.startswith("$CMD:SET") for c in rig.hv.port.sent)   # never writes


def test_hv_value_parsing():
    from laserdaq.hv import parse_value
    assert parse_value("#CMD:OK,VAL:185.00;") == "185.00"      # real answer on the lab PC
    assert parse_value("#CMD:OK,VAL:0") == "0"
    assert parse_value("#CMD:OK") == ""
    with pytest.raises(RuntimeError):
        parse_value("#CMD:OK,VAL:1.0;2.0;")                    # several channels: refused


def test_hv_retries_garbled_answer_but_not_err(cfg):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    rig.hv.port.garbled = ["#CMD:OK\r\n", "#CMD:OK,VA"]       # value-less, then cut-off line
    assert rig.hv.read()["vset_v"] == 150.0                     # third try is good
    rig.hv.port.garbled = ["", "", ""]                          # no answer at all
    with pytest.raises(RuntimeError, match="no valid answer"):
        rig.hv.read()
    rig.hv.port.garbled = [OSError("device reports readiness to read but returned no data")]
    assert rig.hv.read()["vmon_v"] == 150.0                     # port hiccup: retried
    rig.hv.port.garbled = ["#CMD:ERR,VAL:PAR\r\n"]            # a real refusal: no retry
    with pytest.raises(RuntimeError, match="refused"):
        rig.hv.read()


def test_scan_region_refuses_points_off_the_strips(cfg, tmp_path):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    writer, _ = scan.start_run(rig, tmp_path / "r.h5", LAB, RUN)
    rig.stages.region = {"x": [154.0, 156.0], "y": [114.0, 116.0]}
    pts = scan.xy_points([155.0, 157.0], [115.0], 145.0)          # 157.0 is outside the region
    with pytest.raises(ValueError, match="scan region"):
        scan.take_points(rig, writer, pts, progress=False)
    assert writer.n_committed == 0                                  # refused before any point
    writer.close()


def test_stage_limits_and_z_order(cfg):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    with pytest.raises(ValueError):
        rig.stages.move_to(100.0, 115.0, 145.0)      # X outside operational limits
    ax = rig.stages.axes
    rig.stages.move_to(155.0, 115.0, 100.0)
    ax["z"].moves.clear(); ax["x"].moves.clear()
    rig.stages.move_to(156.0, 115.0, 145.0)          # Z goes toward the sensor: Z last
    assert ax["z"].moves == [145.0] and ax["x"].moves == [155.95, 156.0]


def test_no_trigger_fails_cleanly(cfg):
    lab, run = cfg
    rig = fake.fake_rig(lab, run, laser_on=False)
    with pytest.raises(RuntimeError, match="no trigger"):
        rig.scope.acquire(1)


def test_scope_settings_mismatch_refuses(cfg, tmp_path):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    rig.scope.inst.settings["ch2_scale"] = "0.05"
    with pytest.raises(RuntimeError, match="ch2_scale"):
        scan.start_run(rig, tmp_path / "r.h5", LAB, RUN)


def test_run_write_read_resume(cfg, tmp_path):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    path = tmp_path / "run.h5"
    pts = scan.xy_points([154.0, 155.0], [114.5, 115.0], 145.0, reference=(155.0, 115.0),
                         every_rows=1)
    writer, _ = scan.start_run(rig, path, LAB, RUN)
    scan.take_points(rig, writer, pts[:3], progress=False)
    writer.close()
    with pytest.raises(FileExistsError):              # never overwrite a run
        RunWriter(path, 5, 4, 1000)
    writer, _ = scan.start_run(rig, path, LAB, RUN, resume=True)
    scan.take_points(rig, writer, pts, progress=False)
    writer.close()
    r = read_run(path)
    assert r["n_points"] == len(pts)
    assert r["codes"].shape == (len(pts), 50, 4, 200)    # RAW: 100 ns at 2 GSa/s
    assert r["codes"].dtype == np.uint8                  # BYTE (T2)
    assert list(r["points"]["kind"]).count(scan.REFERENCE) == 3
    assert np.allclose(r["points"]["y_read_mm"], [p[2] for p in pts])
    assert r["attrs"]["run_config_sha256"] == config.load(RUN)[2]


def test_planned_stop_and_resume(cfg, tmp_path):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    path = tmp_path / "t7.h5"
    pts = scan.xy_points([154.0, 155.0], [114.5, 115.0], 145.0, reference=(155.0, 115.0), every_rows=0)
    writer, _ = scan.start_run(rig, path, LAB, RUN)
    with pytest.raises(KeyboardInterrupt):                # test T7: planned stop
        scan.take_points(rig, writer, pts, progress=False, stop_after=2)
    writer.close()
    assert read_run(path)["n_points"] == 2
    writer, _ = scan.start_run(rig, path, LAB, RUN, resume=True)
    scan.take_points(rig, writer, pts, progress=False)    # resume finishes the list
    writer.close()
    r = read_run(path)
    assert r["n_points"] == len(pts)
    assert np.allclose(np.column_stack([r["points"][k] for k in ("kind", "x_mm", "y_mm", "z_mm")]), np.array(pts, float))


def test_features_on_fake_pulse(cfg):
    lab, run = cfg
    rig = fake.fake_rig(lab, run)
    rig.stages.move_to(155.0, 115.0, 145.0)          # spot on the middle strip (channel 3)
    codes, pre, _ = rig.scope.acquire(200)
    v = scope.to_volts(codes, pre)
    t_ns = scope.time_axis(pre[1], codes.shape[-1]) * 1e9
    f = features.pulse_features(v[:, 1:], t_ns, (0, 40), (45, 60))
    mid = f["amp_fit_mv"][:, 1]
    assert 45 < np.median(mid) < 80                   # fake pulse: 80 mV scale, peak ~58 mV
    assert abs(np.median(f["t_cfd_ns"][:, 1]) - 50) < 1.0
    assert np.median(f["noise_mv"][:, 1]) == pytest.approx(1.0, rel=0.3)


def test_cfd_backward_ignores_early_noise_spike():
    t = np.arange(200) * 0.1
    v = -np.where(t > 10, 0.05, 0.0)
    v[50] = -0.04                                     # early spike above 50% of 50 mV
    f = features.pulse_features(v[None], t, (0, 4), (4, 15))
    assert f["t_cfd_ns"][0] == pytest.approx(10.05, abs=0.06)
