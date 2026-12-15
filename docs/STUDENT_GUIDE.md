# Student guide: laser TCT data taking

For the order of the measurements on a new sensor, see `docs/MEASUREMENT_GUIDE.md`.

## 1. The setup in words
A pulsed laser (NKT PILAS, firing at 1 kHz now) shines on an AC-LGAD strip sensor. A small part of the laser light goes to the
oscilloscope as a **sync** signal on channel 1; it is the trigger. The strips are read out on channels 2, 3 and 4 (direct cable, no amplifier);
their pulses are **negative**. Three motorised stages (X, Y, Z) move the laser spot relative to the sensor. A CAEN supply
puts the bias voltage (HV) on the sensor and we read back voltage and current at every point.

One **point** = the stages move to (x, y, z), then the scope records many waveforms (50 by default) on all four channels.
A **run** = a list of points, stored in one file. Run types: pedestal (beam blocked, noise), focus (profile across a strip edge at several Z),
xy (grid at fixed Z), bias (one xy scan per HV value). See docs/PLAN.md for the details and the open questions.

## 2. What is a run file?
A small text file in `configs/runs/` (TOML format), one per measurement. It holds the sensor name, operator, number of waveforms,
which channels are strips, the laser settings you typed in by hand, how the waveforms are transferred, the **expected scope settings**
(`[scope.expected]`) and the `[scan]` table (the positions). `configs/lab.toml` holds the fixed lab facts: ports, serial numbers and safety limits.

Rules: copy an example and edit the copy; values marked `EXAMPLE` or `CHECK` are placeholders; the run **refuses to start** if the scope
answers something different from `[scope.expected]` (print the real settings with notebook 00). The text of both files and their hash are
stored inside the data file, so every data file knows how it was taken.

## 3. What is inside a data file?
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

## 4. Reading a file
```python
from laserdaq import storage
from laserdaq.scope import to_volts, time_axis

r = storage.read_run("output/2026-12-14/xy_example/xy_example.h5")   # a dict of NumPy arrays
r["n_points"], r["codes"].shape, r["attrs"]["run_sensor_id"]
r["points"]["x_read_mm"]                      # one value per point
```
`read_run(path, load_codes=False)` skips the big array. Only finished ("committed") points are returned.
A file that is still being written is locked: copy it first.

## 5. Volts and time
The scope sends integer codes. With the 10 numbers of the preamble:
`voltage = (code - y_reference) * y_increment + y_origin` and `time = (index - x_reference) * x_increment + x_origin`.
In code (to_volts gives every point its own scale):
```python
v = to_volts(r["codes"], r["preamble"])        # volts, holes become NaN; shape as codes
t_ns = time_axis(r["preamble"][0, 1], v.shape[-1]) * 1e9   # nanoseconds, here for channel index 1 (= scope channel 2)
```
For pulse properties use `features.pulse_features(v_strips, t_ns, baseline_ns, signal_ns)`; the windows are in ns on this time axis (CHECK them for the real timebase).

## 5b. Plots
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

## 5c. One program per instrument
Only ONE program may talk to the HV supply (and to the scope) at a time. During a run do **not** use the tct
notebook `05_CAEN_control_panel.ipynb` (not even "refresh status") or any other CAEN tool: the two programs
steal each other's answers and the run stops with an HV read error (seen on 2026-12-14). The supply has no
display: during a run the progress line of the run cell shows the HV it reads at every point
(`HV <VMON> V <IMON> uA`), and every point stores VSET, VMON, IMON and STAT in the data file. Use the tct panel
only between runs, and shut its kernel down before the next run. Check who has the port open with
`fuser -v /dev/serial/by-id/usb-CAEN_SPA._DT55XXE_4_CH_HV_POWER_SUPPLY-if00`.

## 6. The flags
Per waveform and channel (`r["flags"]`, a sum of bits):

| Bit (value) | Meaning |
|---|---|
| 0 (1) | the waveform contains a hole (code 0 = no data) |
| 1 (2) | clipped low (code 1): the signal went below the screen |
| 2 (4) | clipped high (maximum code): the signal went above the screen |
| 3 (8) | within 2 codes of either edge of the screen (nearly clipped) |
| 4 (16) | identical to the previous acquisition (stale data?) |

Test a bit with `(r["flags"] & 2) > 0`. Flagged waveforms are not removed from the file; the analysis decides what to do.

## 7. After a crash
1. Do not delete or edit the file, and do not edit the run file (a changed run file is refused when resuming).
2. A crash of the Python process loses at most the point being taken: the file counts only points that were fully written (`n_committed`).
3. Resume: open the notebook, set `RESUME = True`, run it again from the top. `scan.start_run(..., resume=True)` reopens the file and
   `scan.take_points(...)` continues after the last finished point (the point list must be the same). The scope settings are checked again.
4. A power cut during writing can damage the HDF5 file. **First make a copy** of the file, then try `h5clear -s <copy>` on the COPY only.
5. If the HV or the stages reported a problem, find out why before restarting. Nothing restarts by itself.

## 8. Glossary
* **AC-LGAD**: the type of silicon sensor, with AC-coupled readout strips.
* **Baseline**: the voltage level of a waveform before the pulse (mean in a quiet time window). Amplitudes are measured from it.
* **CFD (constant fraction discriminator)**: a timing method. The time is where the rising edge crosses a fixed fraction (here 50%) of the pulse amplitude, so it does not depend on the pulse size. Here: `t_cfd_ns` in `pulse_features`.
* **Jitter**: the random event-to-event spread of the measured time. Expected jitter = noise / slope of the pulse at the CFD point.
* **Noise**: standard deviation of the baseline window.
* **Pedestal**: a measurement without signal (beam blocked, laser still firing so the scope triggers); it shows the noise and baseline offset.
* **Reference point**: a position revisited during a scan, to see drift.
* **Segmented memory (SGM)**: a scope option that stores many triggers in separate memory segments and lets you read them in one transfer. Notebook 00 prints `*OPT?`; SGM in the answer means it is installed.
* **Sync**: the laser trigger signal on channel 1.
* **Focus**: the Z where the laser spot is smallest; found as the largest edge slope of an amplitude profile.
* **Preamble**: the 10 numbers per channel that convert codes into volts and indices into time.
