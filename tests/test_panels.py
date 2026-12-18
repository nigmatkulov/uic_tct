"""Both operator panels: Connect / Reconnect only READ, and a lost connection is detected."""

import time

import pytest

pytest.importorskip("ipywidgets")
from laserdaq import config
from laserdaq.fake import FakeHVBoard, FakePilas
from laserdaq.hv_control import HVControl
from laserdaq.hv_panel import Panel
from laserdaq.laser import LaserControl
from laserdaq.laser_panel import LaserPanel


def test_hv_reconnect_reads_only(tmp_path):
    lab, _, _ = config.load("configs/lab.toml")
    board = FakeHVBoard()                                  # the "device": keeps its state between connections
    board.ch[0].update(VSET=185.0, on=True, VMON=185.0)
    panel = Panel(lambda: HVControl(lab["hv"], 200, 310, log_dir=tmp_path, port=board), poll_s=0.05)
    panel.connect(); time.sleep(0.2)
    panel.reconnect(); time.sleep(0.2)
    panel.disconnect(); panel.reconnect(); time.sleep(0.2)
    assert not any(c.startswith("$CMD:SET") for c in board.sent)      # nothing was changed
    assert board.ch[0]["on"] and panel.cols[0]["edit"]["VSET"].value == 185.0
    panel.disconnect()


def test_laser_reconnect_reads_only(tmp_path):
    laser = FakePilas()
    laser.v.update(ld=1, f=1_000_000, tune=951)
    panel = LaserPanel(lambda: LaserControl({}, log_dir=tmp_path, port=laser),
                       presets_file=tmp_path / "p.toml", poll_s=0.05)
    panel.connect(); time.sleep(0.2)
    panel.reconnect(); time.sleep(0.2)
    assert all(c.endswith("?") for c in laser.sent)                    # queries only
    assert laser.v["ld"] == 1 and panel.edit["tune"].value == 95.1 and panel.unit.value == "MHz"
    panel.disconnect()


def test_lost_connection_stops_monitor(tmp_path):
    laser = FakePilas()
    panel = LaserPanel(lambda: LaserControl({}, log_dir=tmp_path, port=laser),
                       presets_file=tmp_path / "p.toml", poll_s=0.02)
    panel.connect()
    laser.write = lambda data: (_ for _ in ()).throw(OSError("device disconnected"))   # cable pulled
    time.sleep(0.5)
    assert "connection LOST" in panel.state.value and not panel.thread.is_alive()
    del laser.write                                         # cable back
    panel.reconnect(); time.sleep(0.1)
    assert "emission" in panel.state.value
    panel.disconnect()
