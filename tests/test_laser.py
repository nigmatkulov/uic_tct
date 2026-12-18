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
    assert laser.settings() == {"ts": 0, "f": 1000, "tm": 0, "tune": 500}
    assert not any("=" in c for c in laser.port.sent)


def test_apply_limits_and_tune_mode(ctl):
    assert ctl.apply({"f": 10})[0].startswith("NOT written")             # manual: from 25 Hz
    assert ctl.apply({"tune": 1200})[0].startswith("NOT written")         # 0-1000
    assert ctl.apply({"tm": 1, "tune": 100})[0].startswith("NOT written") # tune only in manual mode
    assert ctl.apply({"f": 2000, "tune": 300}) == ["f: 1000 -> 2000", "tune: 500 -> 300"]
    assert "tune=0300" in ctl.port.sent                                   # 4 digits as in the manual
    assert ctl.log_path.read_text().count("-> done") == 2


def test_emission_needs_interlock(ctl):
    ctl.port.interlock = 0
    assert "interlock open" in ctl.emission(True)[0] and "ld=1" not in ctl.port.sent
    ctl.port.interlock = 1
    assert ctl.emission(True) == ["emission ON: read back ON"]
    assert ctl.emission(False) == ["emission OFF: read back OFF"]


def test_presets_and_run_check(ctl, tmp_path):
    path = tmp_path / "presets.toml"
    save_preset("default", ctl.settings(), path)
    assert compare_preset(ctl.settings(), load_presets(path)["default"]) == []
    ctl.apply({"tune": 400})
    assert compare_preset(ctl.settings(), load_presets(path)["default"]) == ["tune: laser 400 != preset 500"]

    class R:                                                              # a rig with only the laser
        laser = Laser({}, port=ctl.port)
    lab = {"laser": {"presets_file": str(path)}}
    with pytest.raises(RuntimeError, match="no laser preset 'other'"):
        scan.check_laser(R, {"laser": {"preset": "other"}}, lab)
    with pytest.raises(RuntimeError, match="tune: laser 400"):
        scan.check_laser(R, {}, lab)                                      # no preset named: "default"
    ctl.apply({"tune": 500})
    with pytest.raises(RuntimeError, match="emission is OFF"):
        scan.check_laser(R, {}, lab)
    ctl.emission(True)
    attrs = scan.check_laser(R, {}, lab)
    assert attrs["laser_preset"] == "default" and "fake PILAS" in attrs["laser_info"]
