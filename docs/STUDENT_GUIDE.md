# Student guide: laser TCT measurement and analysis, step by step

This guide walks you through one full measurement of an AC-LGAD strip sensor with the laser, from switching on to the
result plots. Every step says **what to run**, **what to type** and **what you should see**. The figures are real
results from 2026-12-15/17 (sensor with pitch 500 um, metal 50 um, strips ch2, ch3, ch4 read out, HV 185 V).
Use the numbers in *italics* as an example of what is normal, not as settings for another sensor.

Part A is the walk-through. Part B (at the end) explains the data file, the flags, what to do after a crash, and a glossary.
The record of every test and result is `docs/test_log.md`; more details on finding the strips and the focus are in
`docs/MEASUREMENT_GUIDE.md`.

# Part A: step by step

## Step 0. Know the setup

A pulsed laser (NKT PILAS, 1 kHz) shines from the top on the sensor. A part of the laser light goes to the scope as a
**sync** signal on channel 1 (Ch1): it is the trigger and the time reference. Three neighbouring strips are read on
ch2, ch3 and ch4 (direct cable, no amplifier). Their pulses are **negative** and small (*up to about 30 mV*).
Three motorised stages (X, Y, Z) move the laser spot. X is across the strips, Z moves the focus.
A CAEN supply gives the bias voltage (HV).

![sensor on the readout board under the laser optics](img/setup_sensor.jpg)

One **point** = the stages move to (x, y, z), then the scope records 50 waveforms on all four channels.
A **run** = a list of points in one HDF5 file, `output/<date>/<run name>/<run name>.h5`.

**Safety rules, always:**
* **HV is set by the operator** with the HV panel (`notebooks/05_hv_panel.ipynb`, instructions in `docs/HV_PANEL.md`).
  The data-taking code only reads it (voltage, current, status at every point) and never changes or ramps it.
  If a run stops because of HV, ask the operator.
* **Only one program per instrument.** Close every other notebook kernel that uses the scope, the stages or the HV
  supply. Press Disconnect in the HV panel before a run, and never use the tct CAEN panel during a run (the supply has no
  display: the run's progress line shows the HV).
* **Only three strips are read.** Every run file has `[scan] region_mm`: the stages refuse any point outside it.
* The scope settings are made on the front panel. The code only reads them and refuses to start if they differ from
  `[scope.expected]` in the run file.

## Step 1. Update the code (every session, lab PC)

```bash
cd ~/work/uic_tct && git checkout -- notebooks && git pull
```
Then restart the kernel of every open notebook (Kernel -> Restart Kernel). A running kernel keeps the old code.
`git checkout -- notebooks` throws away your changes in the notebooks, so **every notebook is back at its fake-data
defaults** after an update. Always type the settings of this guide again.

## Step 2. Check the instruments (nothing moves)

1. HV on by the operator with the HV panel (*185 V, about 0.93 uA, stable*), then **Disconnect** the panel.
   Laser: in the laser panel (`notebooks/05b_laser_panel.ipynb`, `docs/LASER_PANEL.md`) load the run's preset
   (`default`), switch the emission on, **Disconnect**. The run checks the laser against the preset.
2. `notebooks/00_hardware_check.ipynb`: the scope, the three stages and the HV supply answer. The printed scope settings
   must match `[scope.expected]` of the run file.
3. `notebooks/tests/T2_waveform_truth.ipynb`: you should see the laser pulse on a strip, *about 50 ns after the trigger
   and about 1 ns wide*, with no clipping.

For a **new sensor** do first the steps of `docs/MEASUREMENT_GUIDE.md`: signal range (T6a), strip map and scan region
(T6b + A0), focus (02 + A3) and backlash (T4). For the sensor above this is done: *strip centres ch2 155.710,
ch3 156.200, ch4 156.700 mm; focus Z 157.07 mm (spot sigma about 3 um); overshoot 0.05 mm*.

## Step 3. Choose the scope transfer mode (once per setup): T8

The scope can send each waveform in two ways:

| Mode | Samples | Step | What it is |
|---|---|---|---|
| RAW | 200 | 0.5 ns | the real samples at 2 GSa/s |
| NORMal | 1000 | 0.1 ns | an interpolated record that the scope places relative to the trigger |

In RAW mode the first sample is always at the same time, wherever the trigger fell between two samples. The strip pulse is
only 2-3 samples wide, so the measured strip time jumps by about one sample (*400-500 ps*) depending on where the Ch1
edge fell inside a sample. You can see this in A5 on RAW data (right panel: steps of about 400 ps):

![RAW mode: strip time minus Ch1 jumps with the Ch1 sampling phase](img/guide/A5_raw_phase_jumps.png)

`notebooks/tests/T8_trigger_phase.ipynb` measures both modes at the same point. Settings:
```python
USE_FAKE = False
RUN_FILE = "configs/runs/xy_lab.toml"
MOVE_TO_MM = (156.45, 112.25, 157.07)   # between ch3 and ch4; None = stay where you are
STRIPS = (3, 4)
```
What you should see: in NORMal mode Ch1 sits within *about 20 ps* of the trigger and each strip minus Ch1 has one narrow
peak (*about 100 ps*). In RAW mode the spread is larger and ch4 shows two peaks about 500 ps apart.
T8 sets the scope back to RAW at the end.

![T8: RAW against NORMal](img/guide/T8_raw_vs_normal.png)

**Decision (2026-12-15): use NORMal for all timing runs** (`configs/runs/xy_lab_normal.toml`). Old RAW data can still be
analysed with the phase correction of A5 section 0b (`PHASE_CORRECT = True`).

## Step 4. Take the XY scan: 03_xy_scan

The run file `configs/runs/xy_lab_normal.toml` holds the grid: x 155.45-156.95 mm step 10 um across the three strips,
7 rows in y (112.10-112.40, step 0.05 mm), z = 157.07 (focus), a reference point (156.45, 112.25) every 2 rows,
NORMal transfer with 1000 points. *1062 points, about 45 min (2.5 s per point).*

**Before you start:** close all other instrument programs. The run sets the transfer mode (NORMal, 1000 points, BYTE)
itself; the front-panel settings (scale, offset, timebase, trigger) must match `[scope.expected]`, otherwise the run
refuses to start and prints what differs.

Open `notebooks/03_xy_scan.ipynb` and type in the settings cell:
```python
USE_FAKE = False
RESUME = False
RUN_FILE = "configs/runs/xy_lab_normal.toml"
PLOT_CHANNEL = 4
TIME_PER_POINT_S = 2.5
```
Run all cells. The notebook prints the data file name (*`output/2026-12-15/xy_lab_normal/xy_lab_normal.h5`*): write it
down, every analysis notebook needs it. The progress line shows the point number, the time left and the HV it read.
Every `LIVE_EVERY` points the 2 x 2 amplitude maps (ch2, ch3, ch4 and their mean, same colour range) are redrawn:

![live amplitude maps during the scan](img/guide/03_live_maps.png)

What you should see: three vertical bands (one per strip, ch2 and ch3 at lower x than ch4), with a thin dark line in the
middle of each band (the metal strip blocks the light). If the run stops: do not touch the file, set `RESUME = True` and
run the notebook again from the top (Part B, "After a crash"). To watch a run from another notebook without touching the
instruments use `notebooks/03b_monitor.ipynb` (read-only).

## Step 5. Analysis: the common settings

All analysis notebooks are in `notebooks/analysis/` and work the same way:
* Only the first code cell (Settings) is edited. With `MAKE_FAKE_DATA = True` the notebook makes fake data, so you can
  practise anywhere.
* The first notebook that needs pulse features computes them and stores a **feature table** next to the data
  (`features_cfd0.5_amp_fit_up1_sync1200mV.h5`). Other notebooks reuse it. A different `CFD` or `TIMING` gets a new
  file; the notebook refuses to mix them.
* Results and PNGs go into `output/analysis/<run name>/`.

Paste this block at the top of the settings cell of **every** analysis notebook (for the run above):
```python
RUN_FILE = "output/2026-12-15/xy_lab_normal/xy_lab_normal.h5"
MAKE_FAKE_DATA = False
STRIP_WINDOWS = {"baseline_ns": (-8, 40), "signal_ns": (45, 65)}
SYNC_WINDOWS = {"baseline_ns": (-9, -2), "signal_ns": (-2, 10)}
CFD = 0.5
TIMING = {"cfd_level": "amp_fit", "upsample": 1, "sync_level_mv": 1200.0}
```
* **CFD** (constant fraction): the time of a pulse is where its edge crosses `CFD` x amplitude (here 50%).
  `cfd_level = "amp_fit"` takes the amplitude from a parabola through the highest samples (less sensitive to sampling).
* **sync_level_mv**: Ch1 is a clean 0 -> 2.4 V step, so its time is taken at a fixed 1.2 V threshold.
* The windows are in ns after the trigger: baseline = quiet part before the pulse, signal = where the strip pulse is.

## Step 6. Data quality: A2_quality

Extra settings: keep the defaults (`HV_TOLERANCE_V = 1.0`, `REF_STRIPS = [2, 3, 4]`).

What you should see:
1. **Windows** on a few real waveforms: the baseline window is flat, the strip pulse is inside the signal window, the
   Ch1 edge is inside its signal window. If not, fix the windows (for all notebooks).

   ![waveforms with the analysis windows](img/guide/A2_windows.png)
2. **Noise and baseline** per strip: *noise 1.5-1.7 mV*, stable over the run.

   ![noise and baseline per strip](img/guide/A2_noise_baseline.png)
3. **HV**: voltage within `HV_TOLERANCE_V` of the set value, current stable (*0.927-0.943 uA*).
4. **Drift** from the reference point visits: amplitude and time should not move. *Reference amplitude within 1.8%,
   strip time drift at most 19 ps.*

   ![drift of the reference point during the run](img/guide/A2_drift.png)

A run that fails here (noise jumps, HV trips, large drift) is not analysed further: find the cause first.

## Step 7. Position resolution: A4_xy_maps_and_position

Extra settings (the gap between ch3 and ch4):
```python
LEFT_STRIP, RIGHT_STRIP = 3, 4
POSITION_AXIS = "x"
GAP_MM = (156.23, 156.67)
OTHER_RANGE_MM = (112.0, 112.5)
```

What you should see:
1. **Maps** of the amplitude of each strip, of their sum, and of the sharing fraction between ch3 and ch4.

   ![XY maps](img/guide/A4_maps.png)
2. **Profile** across the strips: each strip collects the most under itself, with a dip at its metal, and shares the
   signal with its neighbour in the gap.

   ![amplitude profile across the strips](img/guide/A4_profile.png)
3. **Tilt** of the strips from the equal-sharing line in each row (*-3.8 +- 6.5 mrad: no tilt seen*).
4. **Calibration**: the sharing fraction f = A(Ch3) / (A(Ch3) + A(Ch4)) is converted into a position with a
   polynomial (fitted on half of the data, tested on the other half).
5. **Resolution**: the spread of the reconstructed minus the true stage position, against x and as a histogram.
   *Core sigma 30.6 +- 0.3 um.* It is worse near the metal edges (few points at x = 156.23 fall on the metal: you may
   start `GAP_MM` at 156.24).

   ![position resolution against x](img/guide/A4_resolution_vs_x.png)
   ![residuals: reconstructed minus stage position](img/guide/A4_residuals.png)

## Step 8. Timing: A5_timing

Extra settings:
```python
STRIP_A, STRIP_B = 3, 4
PHASE_CORRECT = True
POSITION_AXIS = "x"
```
(Keep `MIN_AMP_MV`, `N_BINS`, `N_BOOT`, `N_PHASE_BINS` at the notebook values; `MIN_AMP_MV` is an example cut on the
median amplitude of both strips.)

What you should see:
1. **Section 0b, phase table**: the strip time minus Ch1 against the Ch1 sampling phase. With NORMal data it is flat
   (no jumps), so the correction changes almost nothing. With RAW data it shows the steps of Step 3 and removes them.

   ![phase table (NORMal: flat)](img/guide/A5_phase_table.png)
2. **Section 1, CFD time against x**: the leading strip (the larger pulse) and the subleading strip. The time changes
   by about 1.1 ps per um across the gap (the signal travels sideways to the strip). This is a real effect, not noise.

   ![CFD time of leading and subleading strip against x](img/guide/A5_lead_sub_vs_x.png)
3. **Section 1b, histograms** of strip minus Ch1 per point: one peak each (*about 70 ps wide per point*).

   ![time histograms](img/guide/A5_histograms.png)
4. **Sections 2-4**: pooled widths in the gap (*ch3-Ch1 98 ps, ch4-Ch1 97 ps*), Ch1 alone (*about 18 ps*), time walk
   inside points (small) and the jitter estimate (noise / slope). The three-way split of the widths is ill-conditioned
   here; the notebook then gives only an upper bound for Ch1 and says so.

## Step 9. Result plots: A7_results

Extra settings:
```python
SIGNAL_N = 5
MIN_LEAD_MV = 10.0
PHASE_CORRECT = True
POSITION_AXIS = "x"
STRIP_CENTRES_MM = {2: 155.710, 3: 156.200, 4: 156.700}
WEIGHT = "a"
SAVE_PLOTS = True
```
Names used below: in every waveform the
**leading** strip has the largest amplitude A1 (time t1), the **subleading** strip is its neighbour with A2 (time t2).
All times are relative to Ch1.

1. **Section 0b, delay model**: the time of each strip against the distance from its centre, and the cable offsets
   between strips (*ch2-ch3 93 +- 2 ps, ch3-ch4 -3 +- 2 ps*).

   ![delay model](img/guide/A7_delay_model.png)
2. **Plots 1-4, amplitudes**: leading, subleading, their sum and their ratio (*medians 17.0, 10.7 and 28.2 mV*).

   ![amplitude distributions](img/guide/A7_amplitudes.png)
3. **Plot 5, amplitude against position**: leading and subleading cross in the middle of the gap.

   ![amplitude against position](img/guide/A7_amp_vs_position.png)
4. **Plot 6, t1 - t2 against position**: a straight line in the gap, slope about 2.2 ps/um (twice the 1.1 ps/um of
   one strip, because one strip gets later while the other gets earlier).

   ![t(lead) - t(sub) against position](img/guide/A7_lead_minus_sub.png)
5. **Plots 7-8, time resolution against position and against amplitude**, for t1 and for the weighted time
   tx = (A1 t1 + A2 t2) / (A1 + A2). "Ideal" uses the stage position for the delay correction, "realistic" uses the
   position reconstructed from the signals (as in a real detector). *t1: 73.5 (ideal), 86.4 ps (realistic); tx:
   68.8, 70.3 ps.* The resolution gets better with larger amplitude: the timing is limited by the noise.

   ![time resolution against position](img/guide/A7_resolution_vs_x.png)
   ![time resolution against amplitude](img/guide/A7_resolution_vs_amp.png)
6. **Section 9, the method of the KEK Dec 2026 slides**: correct the delay in bins of u = A2 / (A1 + A2), then the
   time walk in amplitude bins, then build tx. The corrections are made on the even y rows and the resolution is
   quoted on the odd rows (never test on the data you calibrated on). *t1 85.7 +- 0.7 ps, tx 69.8 +- 0.5 ps.*

   ![corrected time resolution, slide-9 method](img/guide/A7_slide9.png)

All plots are saved as PNG in `output/analysis/xy_lab_normal/` and the numbers in the summary file there.

## Step 10. Write down the results

Add one line per notebook to `docs/test_log.md` (date, who, run file, the main numbers, comments), then commit.
The results of the run above:

| Quantity | Value | Notebook |
|---|---|---|
| Noise per strip | 1.5-1.7 mV | A2 |
| Reference amplitude stability | within 1.8% over 45 min | A2 |
| Position resolution (ch3-ch4 gap) | 30.6 +- 0.3 um | A4 |
| Strip tilt | -3.8 +- 6.5 mrad (none seen) | A4 |
| Ch1 (sync) time spread | about 18 ps | A5 |
| Transverse delay | about 1.1 ps/um per strip | A5, A7 |
| Time resolution t1, slide-9 method | 85.7 +- 0.7 ps | A7 |
| Time resolution tx, slide-9 method | 69.8 +- 0.5 ps | A7 |

The time resolutions include Ch1 (about 18 ps) and are limited by the noise (no amplifier, mid-gap pulses of about
12 mV on 1.6 mV noise).

# Part B: reference

## B1. What is a run file?
A small text file in `configs/runs/` (TOML format), one per measurement. It holds the sensor name, operator, number of waveforms,
which channels are strips, the laser settings you typed in by hand, how the waveforms are transferred, the **expected scope settings**
(`[scope.expected]`) and the `[scan]` table (the positions). `configs/lab.toml` holds the fixed lab facts: ports, serial numbers and safety limits.

Rules: copy an example and edit the copy; values marked `EXAMPLE` or `CHECK` are placeholders; the run **refuses to start** if the scope
answers something different from `[scope.expected]` (print the real settings with notebook 00). The text of both files and their hash are
stored inside the data file, so every data file knows how it was taken.

## B2. What is inside a data file?
One HDF5 file per run, `output/<date>/<run name>/<run name>.h5`:

| Name | Shape | Meaning |
|---|---|---|
| `codes` | [points, waveforms, channels, samples] | raw scope codes (uint8, or uint16 in WORD format) |
| `preamble` | [points, channels, 10] | the scale of each channel (see below) |
| `wf_time_s` | [points, waveforms] | Unix time of each acquisition |
| `flags` | [points, waveforms, channels] | quality bits |
| `points/<column>` | [points] | one value per point: `kind`, requested `x_mm y_mm z_mm`, read-back `x_read_mm ...`, `t_start_s`, `t_end_s`, `hv_vset_v`, `hv_vmon_v`, `hv_imon_ua`, `hv_stat`, `temp_c` (NaN until a thermometer exists) |
| attributes | | run config text and hash, lab config, scope settings, laser and sensor info, software versions |

`kind` is 0 = scan point, 1 = reference point (drift check), 2 = pedestal. Raw data are never changed; analysis writes new files.

## B3. Reading a file
```python
from laserdaq import storage
from laserdaq.scope import to_volts, time_axis

r = storage.read_run("output/2026-12-14/xy_example/xy_example.h5")   # a dict of NumPy arrays
r["n_points"], r["codes"].shape, r["attrs"]["run_sensor_id"]
r["points"]["x_read_mm"]                      # one value per point
```
`read_run(path, load_codes=False)` skips the big array. Only finished ("committed") points are returned.
A file that is still being written is locked: copy it first.

## B4. Volts and time
The scope sends integer codes. With the 10 numbers of the preamble:
`voltage = (code - y_reference) * y_increment + y_origin` and `time = (index - x_reference) * x_increment + x_origin`.
In code (to_volts gives every point its own scale):
```python
v = to_volts(r["codes"], r["preamble"])        # volts, holes become NaN; shape as codes
t_ns = time_axis(r["preamble"][0, 1], v.shape[-1]) * 1e9   # nanoseconds, here for channel index 1 (= scope channel 2)
```
For pulse properties use `features.pulse_features(v_strips, t_ns, baseline_ns, signal_ns)`; the windows are in ns on this time axis (the values used for the lab runs are in Step 5).

## B5. Plots
Every notebook uses the same look: the CMS style of mplhep, one panel = 6 x 6 inches, "ePIC Laser TCT" above each panel.
For your own plots:
```python
import matplotlib.pyplot as plt
from laserdaq import plotting
plotting.use_style()                                        # once per notebook
fig, ax = plt.subplots(1, 2, figsize=plotting.size(1, 2))   # rows, columns -> 12 x 6 inches
ax[0].plot(t_ns, volts[0, 1] * 1e3); ax[0].set(xlabel="t [ns]", ylabel="amplitude [mV]", title="Ch2")
plotting.show()                                             # adds the labels (title goes to the right)
```
The y axis of a waveform plot is the real input voltage: the scope offset only moves the trace on the screen,
so the baseline is near 0 mV whatever the offset is.

## B6. One program per instrument
Only ONE program may talk to the HV supply (and to the scope) at a time. Before a run press **Disconnect** in
our HV panel (`notebooks/05_hv_panel.ipynb`). During a run do **not** use the HV panel, the tct notebook
`05_CAEN_control_panel.ipynb` (not even "refresh status") or any other CAEN tool: the two programs
steal each other's answers and the run stops with an HV read error (seen on 2026-12-14). The supply has no
display: during a run the progress line of the run cell shows the HV it reads at every point
(`HV <VMON> V <IMON> uA`), and every point stores VSET, VMON, IMON and STAT in the data file. Use the HV panel
only between runs (our panel and the run open the port exclusively, so the second one refuses at once). Check who has the port open with
`fuser -v /dev/serial/by-id/usb-CAEN_SPA._DT55XXE_4_CH_HV_POWER_SUPPLY-if00`.

## B7. The flags
Per waveform and channel (`r["flags"]`, a sum of bits):

| Bit (value) | Meaning |
|---|---|
| 0 (1) | the waveform contains a hole (code 0 = no data) |
| 1 (2) | clipped low (code 1): the signal went below the screen |
| 2 (4) | clipped high (maximum code): the signal went above the screen |
| 3 (8) | within 2 codes of either edge of the screen (nearly clipped) |
| 4 (16) | identical to the previous acquisition (stale data?) |

Test a bit with `(r["flags"] & 2) > 0`. Flagged waveforms are not removed from the file; the analysis decides what to do.

## B8. After a crash
1. Do not delete or edit the file, and do not edit the run file (a changed run file is refused when resuming).
2. A crash of the Python process loses at most the point being taken: the file counts only points that were fully written (`n_committed`).
3. Resume: open the notebook, set `RESUME = True`, run it again from the top. `scan.start_run(..., resume=True)` reopens the file and
   `scan.take_points(...)` continues after the last finished point (the point list must be the same). The scope settings are checked again.
4. A power cut during writing can damage the HDF5 file. **First make a copy** of the file, then try `h5clear -s <copy>` on the COPY only.
5. If the HV or the stages reported a problem, find out why before restarting. Nothing restarts by itself.

## B9. Glossary
* **AC-LGAD**: the type of silicon sensor, with AC-coupled readout strips.
* **Baseline**: the voltage level of a waveform before the pulse (mean in a quiet time window). Amplitudes are measured from it.
* **CFD (constant fraction discriminator)**: a timing method. The time is where the rising edge crosses a fixed fraction (here 50%) of the pulse amplitude, so it does not depend on the pulse size. Here: `t_cfd_ns` in `pulse_features`; the fraction is `CFD` in the analysis settings.
* **Jitter**: the random event-to-event spread of the measured time. Expected jitter = noise / slope of the pulse at the CFD point.
* **Noise**: standard deviation of the baseline window.
* **Pedestal**: a measurement without signal (beam blocked, laser still firing so the scope triggers); it shows the noise and baseline offset.
* **Reference point**: a position revisited during a scan, to see drift.
* **Segmented memory (SGM)**: a scope option that stores many triggers in separate memory segments and lets you read them in one transfer. Notebook 00 prints `*OPT?`; SGM in the answer means it is installed.
* **Sync**: the laser trigger signal on channel 1.
* **Focus**: the Z where the laser spot is smallest; found as the largest edge slope of an amplitude profile.
* **Preamble**: the 10 numbers per channel that convert codes into volts and indices into time.
* **Leading / subleading strip**: in one waveform, the strip with the largest amplitude (A1, time t1) and its neighbour (A2, t2).
* **NORMal / RAW**: the two scope transfer modes (Step 3). Timing runs use NORMal.
* **Weighted time tx**: (A1 t1 + A2 t2) / (A1 + A2), the amplitude-weighted time of the two strips.
* **Transverse delay**: the signal reaches a strip later when the laser hits farther from it (about 1.1 ps per um here).
