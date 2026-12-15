# Where we stopped (2026-12-15, evening) and what to do next

## Done on the lab PC (details in docs/test_log.md)
* T1 connect, T2 waveform truth (BYTE + RAW), T3 speed (2.4 s per point), T4 small run, T7 abort/resume: PASS.
* T5 noise: 2.1 mV rms per strip, about 2x the scope floor (input shorted spec). Understood, not blocking.
* T6a range: PASS (ch4 up to about 30 mV, no clipping).
* T6b: the line 156.0-158.0 mm showed the ch4 strip as a peak about 1 mm wide with the metal dip at x = 156.70 mm.
  The single-erf fit (46 um) is the wrong model; the spot size comes from the metal-dip fit in A0.
* T6b again (2026-12-15): wide line 155.40-157.00 step 10 um across the 3 strips, and a fine line 156.60-156.80
  step 2 um over the ch4 metal. The ch4 metal dip is about 50 um wide (156.678-156.728), edges 2-3 points wide at 2 um:
  the spot sigma is a few um. A0 on the old 10 um line could not fit it (too few points on the edges).
* A0 (2026-12-15): strip centres ch2 155.710, ch3 156.200, ch4 156.700 mm; scan region x 155.45-156.95 mm (in
  xy_lab.toml); ch4 metal centre 156.704 mm; spot sigma 3.4 +- 0.1 um at z 157.07.
* Backlash (T4, 2026-12-15): 0.6 +- 0.2 um without overshoot, 0.0 +- 0.2 um with 0.05 mm: overshoot kept.

## Facts collected (Grigory)
* Sensor: pitch 500 um, metal strip width 50 um; laser from the top, the metal blocks the light.
* X is across the strips. ch2 and ch3 are at lower X than ch4. Only these 3 strips are read: every scan stays inside
  `[scan] region_mm` of the run file (xy_lab.toml: x 155.40-157.00, y 112.0-112.5, CHECK with A0).
* Z = 157.07 mm for now (not focused yet). HV 185 V, set by hand. CAEN supply has no display: never run the tct CAEN
  panel during a run; the run's progress line shows VMON and IMON.

## Next, in this order
1. **Z range for the focus scan** (Grigory): safe Z range and the direction toward the sensor. Then fix `z_mm` in
   `configs/runs/focus_lab.toml` (now a proposal: 156.57-157.57 step 0.1, marked CHECK).
2. **Focus scan** (about 40 min): `notebooks/02_focus_scan.ipynb`, `USE_FAKE = False`,
   `RUN_FILE = "configs/runs/focus_lab.toml"`, `PLOT_CHANNEL = 4`. Then `A3_focus.ipynb` with the run file,
   `MAKE_FAKE_DATA = False`, `STRIP = 4`, `PROFILE_AXIS = "x"`, `MODEL = "dip"`.
3. **XY map** (notebook 03) at the focus Z.

## Before starting
* Mac: `cd ~/work/epic/laser && git push`. Lab PC: `cd ~/work/uic_tct && git checkout -- notebooks && git pull`.
* Shut down every other notebook kernel that uses the instruments (Jupyter: Running Terminals and Kernels).
