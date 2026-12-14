# Plan: laser data taking and analysis (v2, 2026-12-14)

Status: revised after 3 independent reviews (section 11 lists what changed). Every fact below has a source in brackets.
Sources: [tct] = `../tct` docs/configs, [G] = Grigory's answers 2026-12-14,
[R] = TCT review doc https://claude.ai/artifact/8VPSssunvTcWN3zsPja82Q, [M:x] = vendor manual x.
Anything marked **OPEN** is not known yet and must not be guessed in code.

## 1. Goal
Measure AC-LGAD strip sensors with a pulsed laser:
1. **Focus search**: profile across a strip edge (X or Y) at several Z; focal Z = largest edge slope [tct focus_algorithm.md].
2. **XY scan** at fixed Z (the focus) -> time and position resolution [G].
3. **Bias scan**: repeat XY scans at several HV values; later also at several temperatures [G].
Plus two support runs: **pedestal** (laser off, same scope settings) and **reference point**
revisits (drift check) [R: D5, D6].

## 2. Equipment and fixed facts
| Item | Fact | Source |
|---|---|---|
| Laser | NKT Photonics PILAS, control unit EGI-D2-40; fires at 1 kHz now, adjustable | [G] |
| Laser sync out | manual sample says +2.5 V into 50 Ohm, datasheet says +5 V: **measure on the scope in T1**; sync delay 32 +- 5 ns; internal rate 25 Hz to 40 MHz; USB/RS-232 queries exist (e.g. `tune?`) | [M: PILAS manual sample + datasheet, NKT] |
| Scope | Agilent MSO7104B, serial MY50341032, USB (USBTMC), 8-bit ADC, 2 GSa/s with 4 channels on | [tct hardware.md], [R] |
| Scope licenses | MSO, mem8M, MST, E00 (from the About screen) | [tct oscilloscope_configuration.md] |
| Segmented memory | is option SGM / N5454A, up to 2000 segments, re-arm 6 us (5989-7833) or 8 us (5990-4769); **not in the license list, so assumed absent; check once (see 4.1)** | [M: Keysight 5989-7833EN] |
| Channels | Ch1 = laser sync / trigger; Ch2-4 = strips, direct cable, no amplifier; pulses **negative** | [G] |
| Max signal | up to 100 mV | [G] |
| Stages | 3 x Zaber X-LSM200A, serials X=62803, Y=62802, Z=62801; FTDI port by-id path | [tct hardware.md] |
| Stage limits | machine 0-200 mm; operational X 139-171, Y 105-125, Z 0-168.5 mm (valid only for the tct sensor/holder; estimated contact Z = 170 mm); readback tolerance 0.005 mm; settle 0.1 s (X,Y), 0.25 s (Z); machine Z increases toward the sensor | [tct cronus_zaber_motion_safety.json, coordinate_system.md] |
| HV | CAEN DT5519EN, negative, sensor on native channel 0; ASCII over USB serial 9600 8N1 | [tct caen_dt55xxe.md] |
| Thermometer | none yet; added later | [G] |
| DAQ PC | Fedora DAQ machine; may install software; pyvisa allowed, must be tested | [G] |
| Waveforms per point | 50 (maps); reviewers advise >= 500 at the reference point and on one resolution line | [G], review |
| Scope noise | max(0.65% of full scale, 360 uV): ~1.0 mV rms at 20 mV/div, ~52 mV at 1 V/div | [M: datasheet 5990-4769EN] |
| Sampling | 4 channels on: 2 GSa/s, single-shot BW ~ srate/4 = 500 MHz; 2 channels (one of Ch1/2 + one of Ch3/4): 4 GSa/s | [M: datasheet 5990-4769EN] |

## 3. Design principles
- One small Python package `laserdaq/` (target: under ~1,000 lines total), plus notebooks.
- Every module readable on its own; docstrings explain the physics and the units.
- Hardware access only through 3 small classes (Scope, Stages, HV), each with a fake twin for offline tests.
- Raw data are never changed; analysis writes new files.
- Copy proven pieces from tct (scope decode, Zaber limit checks, CAEN protocol) and shrink them [G].

## 4. Data taking

### 4.1 Scope (pyvisa)
- Open with `pyvisa.ResourceManager()`; resource string found once with `list_resources()` and stored in `configs/lab.toml`. If pyvisa cannot open the scope, fall back to the tct direct `/dev/usbtmc0` transport (copy it). **OPEN: which VISA backend works on the DAQ PC (Keysight IO libs or pyvisa-py + pyusb).** Test T1 decides.
- Settings are made by the operator on the front panel (or a saved scope setup) and the code
  **reads them back** at run start (`*IDN?`, `*OPT?`, channel scale/offset/coupling/impedance/BW limit,
  timebase, trigger source/level/slope, acquire type/srate, waveform points mode) and stores the answers in the run file [R: D4].
  Also read `:TRIGger:SWEep?` (must be NORMAL, so a stopped laser gives no fake data) and BW limit (must be OFF).
  The run refuses to start if they differ from the run config.
- Write commands are listed explicitly in `scope.py` (one list, each read back after writing):
  `:WAV:FORMat`, `:WAV:POINts:MODE`, `:WAV:POINts`, `:WAV:UNSigned`, `:WAV:BYTeorder`, `:WAV:SOURce`, `:DIGitize`, and `:RUN` at run end and on any error (`:DIGitize` leaves the scope stopped; tct does the same).
- Every `:DIGitize` has a bounded timeout; a timeout ends the run with a clear error (no infinite wait).
- Vertical setup: V/div chosen so the **largest** expected pulse fills ~70-80% of the screen (absolute noise scales with V/div).
  Starting point for <=100 mV negative pulses: Ch2-4 at 20 mV/div (160 mV span) with the baseline ~1 division below the top;
  the offset is written as a signed number in the run config and checked on screen (sign convention not yet verified).
  Each HV value of a bias scan has its own run config, so V/div can change with gain.
  Volts per code always come from the preamble `y_increment`, never from a hand calculation.
- Transfer format BYTE vs WORD, and points mode NORMAL vs RAW, are **decided by test T2**, not assumed:
  read BYTE and WORD of the same `:DIGitize` (is every WORD code a multiple of 256?), and record the RAW point count
  (RAW may return more points, not fewer). Choose before the first real run; `n_samples` is fixed per run.
- Acquisition loop per point: `:DIGitize CHAN1,CHAN2,CHAN3,CHAN4`, then for each channel `:WAV:SOUR`, `:WAV:PREamble?`, `:WAV:DATA?`.
  The preamble is **per channel** (Ch1 and Ch2-4 have different scales) and is stored for every point.
- Stale-data check: flag a waveform identical to the previous one; check that Ch1 has its sync edge at the expected time. Commands as used and commissioned in tct (`hardware/agilent/multichannel.py`, `optimized_word.py`), checked against the 7000B Programmer's Guide 9018-06827.
- Per waveform and channel, count hole (code 0 -> NaN), clipped (code 1 or max) and near-rail samples (codes from tct `binary_encoding.py`, to be re-checked for BYTE in T2).
- Segmented memory check: read `*OPT?` once (read-only). If SGM is present, a later version can grab 50 triggers per transfer.

### 4.2 Stages (zaber-motion)
- Connect, check the 3 serial numbers, homed state, speed/acceleration (read only). Never home automatically.
- `move_to(x, y, z)`: check every target against machine **and** operational limits **before** sending, move, wait settle time, read back, refuse to acquire if off by more than 0.005 mm [tct motion_safety.md]. Speed/acceleration are compared with the config, not just read.
- Z order in machine terms (machine Z increases toward the sensor): when Z decreases (retract), move Z first; when Z increases (approach), move Z last.
- Limits are valid only for the installed sensor/holder; a new sensor or holder needs a re-survey (**OPEN**).
- Backlash: the 0.005 mm readback is the step count, not the true position. Every XY point is approached from the same direction
  (small overshoot then return, configurable); the approach direction is stored. Serpentine order is kept for rows only if the overshoot is used.
- Ctrl-C / error: stop the stages (controlled stop), leave the run incomplete, never auto-home or auto-resume motion.
- Settle times are provisional; T4 checks that waveforms after a move match waveforms taken later at the same point.

### 4.3 HV and monitoring (CAEN, read only by default)
- Each point: read VMON and IMON of channel 0, store with the point [R: D5].
- Bias scan: set VSET, wait for ramp + stable current, using the commissioned commands from tct `hardware/caen/`
  (max 510 V, current limit, trip time, KILL power-down, LOW current range, 5 V/s ramp [tct caen_dt55xxe.md]).
  Requires `allow_hv_change=True` in the notebook; switching the channel ON from software is **OPEN**.
- Every point: abort if IMON exceeds a software threshold or STAT/alarm bits are set; on abort, Ctrl-C or exception run the ordered ramp-down; OFF is confirmed by a later monitor read.
- HV never changes while the stages move. Bias values are run in up-down order to expose drift and hysteresis.
- The CAEN serial port is exclusive: close the CAEN control-panel notebook during a run.
- Temperature: column reserved, NaN until the thermometer exists; room temperature typed by hand per run meanwhile.
- Laser: rate, tune %, ND filters, wavelength are required run attributes; if the EGI answers read-only queries over USB, read `tune?` per point (T1 checks).

### 4.4 Run types (one notebook each)
| Run | What moves | Typical size |
|---|---|---|
| pedestal | nothing; laser keeps firing (so the trigger works) with the beam **blocked**; plus a few points with the spot off the sensor | 10 points x 50 waveforms |
| focus | one profile axis across a strip edge, at several Z | e.g. 41 points x 10 Z [tct 2026-08-11 run] |
| xy | X and Y grid at fixed Z, serpentine, reference point every N rows | user-defined |
| bias | an xy (or short line) run per HV value | user-defined |

### 4.5 Throughput (estimate, to be measured in T3)
tct reached 6.8-8.0 acquisitions/s with 4 channels in WORD, including an fsync per chunk; 75-82% of the time was
channel transfer of only ~2 kB each, which points to per-command latency [tct oscilloscope_configuration.md].
So BYTE alone may gain little. A 1 kHz laser is not the limit. T3 measures a per-point time budget
(move + settle + 50 acquisitions + HV read + write) and predicts the full run time before a long scan.

## 5. Output storage
- One HDF5 file per run (`h5py`), on a **local disk**, created in create-new mode (never overwritten). Bias scan: one file per HV value with a shared `scan_id`.
- Layout (n_wf = waveforms per point, an attribute, default 50):
  - `/codes` uint8 [n_points, n_wf, 4, n_samples] (uint16 if T2 chooses WORD), chunk = 1 point, gzip level 1 (no shuffle: it does nothing for 1-byte data).
  - `/preamble` float64 [n_points, 4, 10] (per channel, per point).
  - `/wf_time_s` float64 [n_points, n_wf] (UTC of each acquisition), `/flags` uint8 [n_points, n_wf, 4] (hole, clip, near-rail, stale).
  - `/points` table: index, kind (scan/reference/pedestal), requested and read-back x,y,z mm, approach direction, t_start, t_end,
    hv_vset_v, hv_vmon_v, hv_imon_ua, hv_status, temp_c, laser_tune, status.
  - attrs: schema_version, run type, run config text + SHA-256, scope `*IDN?`/`*OPT?` and all settings read back, stage serials/firmware,
    HV settings (VSET, ISET, ramp, trip), laser (wavelength, rate, tune, ND filters), sensor ID, strip-to-channel map, operator,
    focus run used for Z, git commit + dirty flag, package versions, units.
- Voltage = (code - y_reference) * y_increment + y_origin; time = (i - x_reference) * x_increment + x_origin (Agilent preamble; tct).
- Commit rule: write codes, preamble and points row -> flush -> `os.fsync` -> raise `attrs["n_committed"]` -> flush + fsync.
  Resume trusts only rows below `n_committed` and refuses if the config hash or read-back settings differ; it re-checks stage position, scope and HV.
- Honest guarantee: a **process** crash loses at most one point; a **power** loss may damage the file (HDF Group forum). Student guide covers `h5clear -s` on a copy.
- One reader `read_run(path) -> (arrays, metadata)`; nothing else opens the file. Files being written are locked: copy before reading elsewhere; no SWMR.
- Size check: 1 point = 4 x 50 x 1000 B = 200 kB raw (1000-point BYTE): 410-point focus run ~ 82 MB, 30 x 30 XY ~ 180 MB before compression.
- Final analysis format (ROOT vs HDF5) is decided later [G]; analysis reads through one reader function so it can change.

## 6. Code layout
```
laser/
  laserdaq/  config.py scope.py stages.py hv.py storage.py scan.py features.py fake.py
  configs/   lab.toml (ports, serials, limits)   runs/*.toml (one per measurement)
  notebooks/ 00_hardware_check  01_pedestal  02_focus_scan  03_xy_scan  04_bias_scan
             tests/  (test notebooks, see TEST_PLAN)   analysis/ (see ANALYSIS_PLAN)
  tests/     pytest, fake hardware only
  docs/      PLAN.md TEST_PLAN.md ANALYSIS_PLAN.md STUDENT_GUIDE.md
```

## 7. Validation (details in TEST_PLAN.md)
- Offline: pytest with fakes for decode, limits, storage round trip, resume, features (< 1 min).
- Hardware checks, run by Grigory, each a short notebook:
  T1 connect (identity, options, settings read back, stage serials, HV monitor), no motion;
  T2 waveform truth: stored waveform vs a front-panel CSV export of the same trigger; BYTE vs WORD; NORMAL vs RAW
     (also compared on timing resolution, and a 2-channel 4 GSa/s option); hole/clip codes in BYTE;
  T3 throughput for 50 waveforms;
  T4 one small 3x3 XY run and read it back;
  T5 pedestal noise at the chosen V/div (beam blocked), channel-to-channel noise covariance;
  T6 spot size: erf fit across a metal edge at the chosen focus (store spot sigma; XY step <= sigma in the gap).

## 8. Analysis (details in ANALYSIS_PLAN.md)
One shared, vectorized `features.py`: polarity flip (pulses are negative), baseline and noise in a fixed
pre-pulse ns window, fixed signal window in ns, amplitude (max and parabola fit), CFD times (fraction stored)
searched backward from the peak, slope at the CFD point (jitter = noise/slope), charge, rise time, undershoot,
total amplitude and sharing fraction across strips; Ch1 edge time and amplitude per waveform [R: A1-A7].
Timing: robust Gaussian-core width; three-way method sigma(2-1), sigma(3-1), sigma(2-3) to separate the Ch1
reference term; laser sigma_t has no Landau term, so it is not a MIP time resolution.
Position: local calibration per gap, separate calibration and evaluation rows, residual RMS vs stage position.
Precision: an rms from N=50 has ~10% relative error, hence >= 500 waveforms for resolution points.

## 9. Open questions (ask, do not guess)
1. Does the PILAS sync keep running with emission off / standby? Is there a beam block or shutter?
2. Same sensor and holder as tct (are the X/Y/Z limits still valid)? May XY move at measurement Z (~145 mm), or must Z retract first?
3. Bias scans: HV values, current threshold, settle time; may software switch HV ON?
4. Laser wavelength and illumination side (top/back); may the code read the EGI over USB (read only)?
5. Are the strips not read out terminated in 50 Ohm or floating? Any protection allowed before the scope inputs?
6. Target precision on time and position resolution, and acceptable run time per XY map.
7. Reference point location and revisit interval (e.g. every N rows or M minutes) and pass/fail threshold.
8. Is the DAQ PC on a UPS, is the data disk local, and how is it backed up? Data directory and run naming.
9. Final V/div and offset (after T5), and the real maximum amplitude at the highest bias.

## 10. Milestones
M1 plan reviewed -> M2 package + offline tests -> M3 hardware check notebooks (Grigory runs) ->
M4 test plan done -> M5 analysis plan + notebooks. Commit after each.

## 11. Changes after the independent reviews (2026-12-14)
Three Opus reviewers (data taking + safety, storage + code, physics) read v1. Accepted:
- Pedestal with beam blocked (trigger keeps running), bounded `:DIGitize` timeout, pedestal as 10 x 50 waveforms.
- Preamble per channel and per point; `x_reference` in the time formula; volts/code from the preamble.
- BYTE vs WORD and NORMAL vs RAW decided by measurement (T2), not assumed; RAW may return more points.
- Explicit list of write commands, read back, `:RUN` at the end; trigger sweep NORMAL and BW limit OFF checked.
- Stale-waveform and Ch1-edge checks; hole/clip/near-rail flags.
- Z order stated in machine coordinates; machine + operational limits; controlled stop; one-direction approach for backlash.
- HV safety envelope from tct, IMON/alarm abort, ordered ramp-down, no HV change during motion, up-down bias order.
- Storage commit rule with `n_committed` + fsync; honest crash guarantee; no shuffle for uint8; richer metadata; one file per HV value.
- Throughput: measure a per-point budget instead of extrapolating.
- Physics: jitter budget (noise/slope), V/div per HV, spot-size measurement, three-way timing, >= 500 waveforms for resolution points, laser settings as required attributes.
Not accepted as facts yet (unverified): stage accuracy/backlash numbers from a reseller page for the LSM family; offset sign convention; whether pyvisa-py needs another udev rule. These are checked in T1/T2 or asked.

## 12. Code review of the first build (2026-12-14)
An independent Opus reviewer read the package. Fixed: `to_volts` now gives every point its own
scale (was silently wrong when n_points == n_waveforms); HV ramp-down always sends OFF even with an
alarm; timebase values (~1e-8 s) are now really compared; acquire type/mode, trigger sweep and
source are always checked; transfer settings are read back; preamble format/type/count checked and
re-read at the end of each point; Ctrl-C during `:DIGitize` sends a device clear; resume checks the
point list, lab config and scope settings; HV check also needs the channel ON and VMON = VSET;
deceleration checked; `Rig.close()` closes everything; hole inside the signal window gives NaN area.
Open for Grigory: the one-direction XY approach (overshoot 0.05 mm) differs from tct's accepted
"no overshoot" policy; HV is not ramped down automatically on an error (operator decides).

## 13. Decisions from Grigory (2026-12-14, evening)
- HV is set and switched by the operator only. `hv.py` is now read-only (no set, no ramp-down);
  notebook 04 asks the operator to set each value and waits until VSET = VMON = value. On an error
  the stages stop and HV is left alone.
- Laser settings are typed into the run file (not read over USB). Wavelength 1054 nm (to be confirmed), lit from the top.
- Strips that are not read out are not terminated (floating): recorded in every run file.
- Same sensor and holder as tct, so the operational limits stay. XY moves happen at the scan Z;
  in focus scans all X/Y points of one Z are finished before Z changes.
- Data directory is chosen by the operator (`DATA_DIR` in each notebook).
- No resolution targets are given on purpose; run length follows from the number of points and triggers.
- No dedicated pedestal run (Grigory): noise comes from the pre-pulse window of every waveform; notebook 01 stays as an optional tool. Not covered: laser-driver pickup at the pulse time.

## 14. Later decisions and environment (2026-12-14, night)
- Sensor geometry for the analysis: strip pitch 500 um, strip width 50 um (gap 450 um). Set in the A4
  settings cell (`PITCH_UM`, `STRIP_WIDTH_UM`); the binary resolution pitch/sqrt(12) = 144 um is shown as a reference.
- The stage axis across the strips is a notebook setting (`POSITION_AXIS`); currently believed to be X (CHECK).
- Python 3.11 to 3.14: h5py 3.16 has no ready-made wheels for newer versions (3.15 failed on macOS).
- Storage stays HDF5 (one file per run, crash-safe appends); a converter to ROOT can be added if wanted.
