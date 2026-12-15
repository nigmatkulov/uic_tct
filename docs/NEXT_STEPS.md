# Where we stopped (2026-12-15, 00:35) and what to do next

## Done on the lab PC (details in docs/test_log.md)
* T1 connect, T2 waveform truth (BYTE + RAW), T3 speed (2.4 s per point), T4 small run, T7 abort/resume: PASS.
* T5 noise: 2.1 mV rms per strip, about 2x the scope floor (input shorted spec). Understood, not blocking.
* T6a range: PASS (ch4 up to about 30 mV, no clipping).
* T6b: the line 156.0-158.0 mm showed the ch4 strip as a peak about 1 mm wide with the metal dip at x = 156.70 mm.
  The single-erf fit (46 um) is the wrong model; the spot size comes from the metal-dip fit in A0.

## Facts collected (Grigory)
* Sensor: pitch 500 um, metal strip width 50 um; laser from the top, the metal blocks the light.
* X is across the strips. ch2 and ch3 are at lower X than ch4. Only these 3 strips are read: every scan stays inside
  `[scan] region_mm` of the run file (xy_lab.toml: x 155.40-157.00, y 112.0-112.5, CHECK with A0).
* Z = 157.07 mm for now (not focused yet). HV 185 V, set by hand. CAEN supply has no display: never run the tct CAEN
  panel during a run; the run's progress line shows VMON and IMON.

## Next, in this order
1. **A0 on the old T6 line** (2 min, nothing moves): `notebooks/analysis/A0_line_profile.ipynb` with
   `RUN_FILE = "output/2026-12-14/T6_edge_scan/T6_edge_scan.h5"`, `MAKE_FAKE_DATA = False`. Checks the metal-dip fit on
   real data (spot sigma of ch4). The strip map will be incomplete (that line covered only ch4).
2. **T6 again, a line across all 3 read-out strips** (about 7 min): `notebooks/tests/T6_range_and_spot.ipynb` with
   `USE_FAKE = False`, `RUN_FILE = "configs/runs/xy_lab.toml"`, `DATE = "2026-12-15"`, `RESUME = False`,
   `POINT_MM = (156.45, 112.25, 157.07)`, `EDGE_AXIS = "x"`, `EDGE_START, EDGE_STOP, EDGE_STEP = 155.40, 157.00, 0.01`,
   `EDGE_FIXED = 112.25`, `EDGE_Z = 157.07`, `EDGE_CHANNEL = 4`.
3. **A0 on the new line** (`output/2026-12-15/T6_edge_scan/T6_edge_scan.h5`): strip centres of ch2-ch4, the exact
   region for `region_mm`, spot sigma from each metal dip.
4. **Backlash check** (T4 notebook, `RUN_BACKLASH = True`, edge values from A0): decides `approach_overshoot_mm`.
5. **Focus scan** (notebook 02) across a metal dip at several Z: best Z, then XY maps (notebook 03) at that Z.

## Before starting
* Mac: `cd ~/work/epic/laser && git push`. Lab PC: `cd ~/work/uic_tct && git checkout -- notebooks && git pull`.
* Shut down every other notebook kernel that uses the instruments (Jupyter: Running Terminals and Kernels).
