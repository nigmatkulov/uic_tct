"""HV operator control on the fake 4-channel board: limits, order, read-back, ON rules."""

import pytest

from laserdaq import config
from laserdaq.fake import FakeHVBoard
from laserdaq.hv_control import HVControl, stat_text


@pytest.fixture
def hv(tmp_path):
    lab, _, _ = config.load("configs/lab.toml")
    return HVControl(lab["hv"], max_vset_v=200.0, max_iset_ua=310.0, log_dir=tmp_path, port=FakeHVBoard())


def test_connect_reads_only(hv):
    assert hv.board["BDNAME"] == "DT5519E"
    assert not any(c.startswith("$CMD:SET") for c in hv.port.sent)      # connecting changes nothing
    assert not any("CH:4" in c for c in hv.port.sent)                   # never the group address


def test_limits_refuse_everything(hv):
    msgs = hv.apply(0, {"VSET": 250.0, "RUP": 5.0})                     # above the operator limit
    assert msgs[0].startswith("NOT written") and not any(c.startswith("$CMD:SET") for c in hv.port.sent)
    assert hv.apply(0, {"RUP": 150.0})[0].startswith("NOT written")     # manual: 1-100 V/s
    assert hv.apply(0, {"ISET": 400.0})[0].startswith("NOT written")
    assert hv.apply(0, {"TRIP": 5.0})[0].startswith("NOT written")         # only read, never set


def test_apply_writes_changes_voltage_last_and_reads_back(hv):
    msgs = hv.apply(1, {"VSET": 150.0, "ISET": 100.0, "RUP": 10.0, "RDW": 5.0})   # RDW unchanged
    sets = [c for c in hv.port.sent if c.startswith("$CMD:SET")]
    assert sets == ["$CMD:SET,CH:1,PAR:ISET,VAL:100.00", "$CMD:SET,CH:1,PAR:RUP,VAL:10",
                    "$CMD:SET,CH:1,PAR:VSET,VAL:150.00"]
    assert not any("CHECK" in m for m in msgs)
    assert hv.settings(1)["VSET"] == 150.0
    assert hv.log_path.read_text().count("$CMD:SET") == 3


def test_current_range(hv):
    hv.max_iset_ua = 2000.0                                                      # operator limit above LOW full scale
    assert hv.apply(2, {"IMRANGE": "HIGH"})[0].endswith("(read back HIGH)")
    assert hv.apply(2, {"ISET": 1000.0})[0].startswith("ch2 ISET")              # allowed in HIGH (IMAXH 3100)
    assert "lower ISET too" in hv.apply(2, {"IMRANGE": "LOW"})[0]               # 1000 uA does not fit LOW
    assert hv.apply(2, {"IMRANGE": "LOW", "ISET": 300.0})[-1].startswith("ch2 ISET")
    sets = [c for c in hv.port.sent if c.startswith("$CMD:SET")]
    assert sets[-2:] == ["$CMD:SET,CH:2,PAR:IMRANGE,VAL:LOW", "$CMD:SET,CH:2,PAR:ISET,VAL:300.00"]   # range first


def test_on_refused_with_alarm_and_off(hv):
    hv.apply(0, {"VSET": 100.0})
    hv.port.alarm = 0x80
    assert "NOT switched on" in hv.switch_on(0)[0]
    hv.clear_alarm()
    assert "ON sent" in hv.switch_on(0)[0]
    assert hv.monitor(0)["stat"] & 0x1
    hv.all_off()
    assert not hv.monitor(0)["stat"] & 0x1


def test_record_sqlite(hv):
    import time
    from laserdaq.hv_control import read_record
    t0 = time.time() - 1
    hv.record({c: hv.monitor(c) for c in hv.channels})
    hv.record({c: hv.monitor(c) for c in hv.channels})
    r = read_record(hv.record_path, channel=3, t0_s=t0)
    assert r["vmon_v"].shape == (2,) and r["stat"].dtype.kind == "i"
    assert read_record(hv.record_path, channel=3, t1_s=t0)["time_s"].size == 0


def test_no_record_yet(tmp_path, capsys):
    from laserdaq.hv_control import read_record
    from laserdaq.hv_panel import plot_record
    with pytest.raises(FileNotFoundError):
        read_record(tmp_path / "hv.sqlite3")
    plot_record(tmp_path / "hv.sqlite3")                  # Run All before Connect: a note, no error
    assert "press Connect" in capsys.readouterr().out


def test_stat_text():
    assert stat_text(0) == "OFF" and stat_text(0x3) == "ON, RAMP UP" and "TRIP" in stat_text(0x80)
