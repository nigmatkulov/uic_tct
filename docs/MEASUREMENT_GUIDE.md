# Measurement guide: from a new sensor to an XY map

Step by step, in the order we did it on 2026-12-14/15 (AC-LGAD, pitch 500 um, metal 50 um, ch2-ch4 read out).
The numbers in *italics* are the values found for that sensor: use them as an example, not as settings.
Results of every step go into `docs/test_log.md`. Lines marked **TO FILL** need an answer from Grigory.
The step-by-step walk-through with figures, from the XY scan to the result plots, is `docs/STUDENT_GUIDE.md`.

Before each session: on the lab PC `cd ~/work/uic_tct && git checkout -- notebooks && git pull`, then restart the kernel of
every open notebook (a running kernel keeps the old code). Only one program per instrument: close every other kernel that
uses the scope, stages or HV supply, and never run the tct CAEN panel during a run (the supply has no display; the run's
progress line shows the HV).

## 1. Put the sensor in

1. HV off and at 0 V (set by hand by the operator; this code never sets HV). Laser off or shutter closed.
2. Move the stages away from the sensor holder. **TO FILL:** safe parking position.
3. Mount the board (16-channel readout board, sensor under the focusing optics, see `docs/img/setup_sensor.jpg`).
   **TO FILL:** how the board is fixed and aligned, ESD precautions.
4. Cables: laser sync to scope ch1; three **neighbouring** strips to ch2, ch3, ch4 (50 ohm inputs). Write in the run file
   which strips are read and what happens to the others (`unread_strips`, *not terminated (floating)*).
5. Check the stage limits in `configs/lab.toml` (`operational_limits_mm`) for this holder. *Z max 162 mm* (165 is too close).
6. HV on by hand to the operating voltage (*185 V*), current stable (*about 0.93 uA*).

## 2. Check the instruments (no stage movement)

1. `notebooks/00_hardware_check.ipynb` (real mode): the scope, stages and HV answer; copy the printed scope settings into
   `[scope.expected]` of the run file.
2. `notebooks/tests/T1` (connect) and `T2_waveform_truth` (format and pulse): you should see the laser pulse on a strip
   (*about 50 ns after the trigger, about 1 ns wide*) and the screen range must contain it.
   **TO FILL:** how the spot is first brought onto a read strip for a new sensor (position from the drawing, by eye, ...).
3. Note the stage position where the pulse is seen: it is the first reference point and Z (*156.45, 112.25, 157.07*).

## 3. Find the operating range

**3a. Signal range** (`T6_range_and_spot.ipynb`, part a): 200 waveforms at the strongest point. PASS = no clipped or
near-rail codes. *Max signal about 30 mV with 20 mV/div, offset -60 mV.* If it clips, change the scope scale/offset and
the run file.

**3b. Where the read strips are** (`T6_range_and_spot.ipynb`, part b, then `analysis/A0_line_profile.ipynb`):
1. A line across the strips at the reference y and z, wide enough to cover all three read strips plus some margin:
   `EDGE_AXIS = "x"`, `EDGE_START, EDGE_STOP, EDGE_STEP = 155.40, 157.00, 0.01`, `EDGE_FIXED = 112.25`, `EDGE_Z = 157.07`,
   `EDGE_CHANNEL = 4` (*161 points, about 7 min*).
2. A0 on that file (`RUN_FILE = <printed file>`, `MAKE_FAKE_DATA = False`): strip centres and the suggested scan region.
   *ch2 155.710, ch3 156.200, ch4 156.700 mm; region x 155.46-156.95.* A warning means the line missed part of a strip:
   make it longer.
3. Put the region into `[scan] region_mm` of the run files (`xy_lab.toml`, `focus_lab.toml`). From now on no point outside
   it is measured, so the unread neighbours are never scanned. Choose the reference point between two read strips
   (*156.45, midway ch3-ch4*).

## 4. Find the focus (Z)

1. A fine line across one metal strip: `T6` part b with *156.60-156.80 step 0.002* (101 points), then A0 with
   `DIP_CHANNEL = 4`. The dip fit gives the spot sigma at this Z (*3.4 um at 157.07*). With a 10 um step the edges have too
   few points and the fit is refused (correct).
2. Focus scan: `configs/runs/focus_lab.toml` repeats that line at several Z (*156.57-157.57 step 0.1, 946 points, about
   40 min*). Stay below the Z limit. Run `notebooks/02_focus_scan.ipynb` (`RUN_FILE = "configs/runs/focus_lab.toml"`,
   `PLOT_CHANNEL = 4`).
3. `analysis/A3_focus.ipynb` (`STRIP = 4`, `PROFILE_AXIS = "x"`, `MODEL = "dip"`): sigma per Z, the smallest one, the
   largest-slope Z (tct method) and a fit of sigma(Z) for the focus. *Focus 157.07 (fit 157.087 +- 0.002), sigma 3.2 um,
   Rayleigh range 0.16 mm; the spot moves -15.7 um in x per mm of Z.* Put the focus Z into `xy_lab.toml`.

## 5. Stage backlash (once per setup)

`T4_small_run.ipynb` with `RUN_FILE = "configs/runs/xy_lab.toml"`, `RUN_BACKLASH = True`, `STOP_AFTER = None` (edge values
in the notebook: the left edge of the ch4 metal). *0.6 +- 0.2 um without overshoot, 0.0 with 0.05 mm: keep
`approach_overshoot_mm = 0.05`.*

## 5b. Scope transfer mode (once per setup)

`notebooks/tests/T8_trigger_phase.ipynb` (`USE_FAKE = False`, `MOVE_TO_MM = (156.45, 112.25, 157.07)`, `STRIPS = (3, 4)`)
compares RAW (200 samples, 0.5 ns) and NORMal (1000 points, 0.1 ns). *RAW: strip - Ch1 jumps by one sample with the phase
of the Ch1 edge; NORMal: Ch1 vs trigger 20 ps, one peak per strip.* Decided: NORMal for timing runs
(`configs/runs/xy_lab_normal.toml`). Details and plots: student guide, Step 3.

## 6. XY scan

1. Grid in `xy_lab_normal.toml` (as `xy_lab.toml`, but NORMal transfer): x over the region (*155.45-156.95 step 0.01*), y rows (*7 rows, 112.10-112.40 step 0.05*, enough
   to measure the strip tilt), z = focus, reference every 2 rows (*1062 points, about 45 min at 2.5 s per point*).
2. `notebooks/03_xy_scan.ipynb`: `USE_FAKE = False`, `RUN_FILE = "configs/runs/xy_lab_normal.toml"`, `PLOT_CHANNEL = 4`,
   `TIME_PER_POINT_S = 2.5`. The 2 x 2 amplitude maps (ch2, ch3, ch4, mean; one colour range) are redrawn every
   `LIVE_EVERY` points. A run started with older code can be watched with `notebooks/03b_monitor.ipynb` (read-only).
   If the run stops: `RESUME = True` and run again.
3. Analysis, in this order (full settings blocks and the expected plots: student guide, Steps 5-9):
   `A2_quality` (windows, noise, HV, drift), `A4_xy_maps_and_position` (`LEFT_STRIP, RIGHT_STRIP = 3, 4`,
   `GAP_MM = (156.23, 156.67)`, `OTHER_RANGE_MM = (112.0, 112.5)`: maps, tilt, position resolution), `A5_timing`
   (`STRIP_A, STRIP_B = 3, 4`), `A7_results` (result plots, time resolution with the slide-9 method).
4. Optional: `python -m laserdaq.to_root <file>.h5 --features` for analysis in ROOT (README).

## Checklist of what each step decides

| Step | Decides | Where it goes |
|---|---|---|
| 2 | scope settings, first reference point and Z | `[scope.expected]`, `reference_xy_mm`, `z_mm` |
| 3a | scope scale and offset | `[scope.expected]` |
| 3b | strip centres, scan region | `region_mm`, `reference_xy_mm`, `x_mm` |
| 4 | focus Z, spot size | `z_mm` of `xy_lab.toml` |
| 5 | stage overshoot | `approach_overshoot_mm` in `lab.toml` |
| 5b | scope transfer mode | `[scope] points_mode`, `points` |
| 6 | maps, tilt, position and time resolution | `output/analysis/...`, `docs/test_log.md` |
