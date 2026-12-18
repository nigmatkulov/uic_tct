"""PILAS laser on the fake controller: reading, limits, emission, presets, run check."""

import pytest

from laserdaq import scan
from laserdaq.fake import FakePilas
from laserdaq.laser import Laser, LaserControl, compare_preset, load_presets, save_preset


@pytest.fixture
def ctl(tmp_path):
    return LaserControl({}, log_dir=tmp_path, port=FakePilas())


def test_read_only_class_sends_no_set(tmp_path):
    laser = Laser({}, port=FakePilas())
    assert laser.settings() == {"ts": 0, "f": 1000, "tm": 0, "tune": 50.0}
    assert not any("=" in c for c in laser.port.sent)


def test_apply_limits_and_tune_mode(ctl):
    assert ctl.apply({"f": 10})[0].startswith("NOT written")             # manual: from 25 Hz
    assert ctl.apply({"tune": 120})[0].startswith("NOT written")          # 0-100 %
    assert ctl.apply({"tm": 1, "tune": 10})[0].startswith("NOT written")  # tune only in manual mode
    assert ctl.apply({"f": 2000, "tune": 95.1}) == ["f: 1000 -> 2000", "tune: 50.0 -> 95.1"]
    assert "tune=0951" in ctl.port.sent                                   # per mille, 4 digits (manual)
    assert ctl.settings()["tune"] == 95.1                                 # tune? answers in percent
    assert ctl.log_path.read_text().count("-> done") == 2


def test_emission_on_off(ctl):
    ctl.port.interlock = 0                         # real laser: field 0 while emission works
    assert ctl.emission(True) == ["emission ON sent: read back ON"]
    assert ctl.emission(False) == ["emission OFF sent: read back OFF"]


def test_presets_and_run_check(ctl, tmp_path):
    path = tmp_path / "presets.toml"
    save_preset("default", ctl.settings(), path)
    assert compare_preset(ctl.settings(), load_presets(path)["default"]) == []
    ctl.apply({"tune": 40.0})
    assert compare_preset(ctl.settings(), load_presets(path)["default"]) == ["tune: laser 40.0 != preset 50.0"]

    class R:                                                              # a rig with only the laser
        laser = Laser({}, port=ctl.port)
    lab = {"laser": {"presets_file": str(path)}}
    with pytest.raises(RuntimeError, match="no laser preset 'other'"):
        scan.check_laser(R, {"laser": {"preset": "other"}}, lab)
    with pytest.raises(RuntimeError, match="tune: laser 40.0"):
        scan.check_laser(R, {}, lab)                                      # no preset named: "default"
    ctl.apply({"tune": 50.0})
    with pytest.raises(RuntimeError, match="emission is OFF"):
        scan.check_laser(R, {}, lab)
    ctl.emission(True)
    attrs = scan.check_laser(R, {}, lab)
    assert attrs["laser_preset"] == "default" and "fake PILAS" in attrs["laser_info"]
