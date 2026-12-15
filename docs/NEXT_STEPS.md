# Where we stopped (2026-12-15, afternoon) and what to do next

## Done on the lab PC (details in docs/test_log.md)
* T1 connect, T2 waveform truth (BYTE + RAW), T3 speed (2.4 s per point), T4 small run, T7 abort/resume: PASS.
* T5 noise: 2.1 mV rms per strip, about 2x the scope floor (input shorted spec). Understood, not blocking.
* T6a range: PASS (ch4 up to about 30 mV, no clipping).
* T6b: the line 156.0-158.0 mm showed the ch4 strip as a peak about 1 mm wide with the metal dip at x = 156.70 mm.
  The single-erf fit (46 um) is the wrong model; the spot size comes from the metal-dip fit in A0.
* T6b again (2026-12-15): wide line 155.40-157.00 step 10 um across the 3 strips, and a fine line 156.60-156.80
  step 2 um over the ch4 metal. The ch4 metal dip is about 50 um wide (156.678-156.728), edges 2-3 points wide at 2 um:
  the spot sigma is a few um. A0 on the old 10 um line could not fit it (too few points on the edges).

## Facts collected (Grigory)
* Sensor: pitch 500 um, metal strip width 50 um; laser from the top, the metal blocks the light.
* X is across the strips. ch2 and ch3 are at lower X than ch4. Only these 3 strips are read: every scan stays inside
  `[scan] region_mm` of the run file (xy_lab.toml: x 155.40-157.00, y 112.0-112.5, CHECK with A0).
* Z = 157.07 mm for now (not focused yet). HV 185 V, set by hand. CAEN supply has no display: never run the tct CAEN
  panel during a run; the run's progress line shows VMON and IMON.

## Next, in this order
1. **A0 on the wide line** (`output/2026-12-15/T6_edge_scan/T6_edge_scan.h5`): strip centres of ch2-ch4 and the
   suggested `region_mm`. Put them in `configs/runs/xy_lab.toml`.
2. **A0 on the fine line** (`output/2026-12-15-fine/T6_edge_scan/T6_edge_scan.h5`, `DIP_CHANNEL = 4`,
   `DIP_HALF_RANGE_UM = 100`): spot sigma from the metal-dip fit.
3. **Backlash check** (T4 notebook, `RUN_BACKLASH = True`, edge values from A0): decides `approach_overshoot_mm`.
4. **Focus scan** (notebook 02) across the ch4 metal dip at several Z: best Z, then XY maps (notebook 03) at that Z.

## Before starting
* Mac: `cd ~/work/epic/laser && git push`. Lab PC: `cd ~/work/uic_tct && git checkout -- notebooks && git pull`.
* Shut down every other notebook kernel that uses the instruments (Jupyter: Running Terminals and Kernels).
