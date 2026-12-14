# Plan: laser data taking and analysis (v1, 2026-12-14)

Status: draft for independent review. Every fact below has a source in brackets.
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
| Laser sync out | +2.5 V into 50 Ohm, internal rate 25 Hz to 40 MHz | [M: PILAS manual sample, NKT] |
| Scope | Agilent MSO7104B, serial MY50341032, USB (USBTMC), 8-bit ADC, 2 GSa/s with 4 channels on | [tct hardware.md], [R] |
| Scope licenses | MSO, mem8M, MST, E00 (from the About screen) | [tct oscilloscope_configuration.md] |
| Segmented memory | is option SGM / N5454A, up to 2000 segments, 6 us re-arm; **not in the license list, so assumed absent; check once (see 4.1)** | [M: Keysight 5989-7833EN] |
| Channels | Ch1 = laser sync / trigger; Ch2-4 = strips, direct cable, no amplifier; pulses **negative** | [G] |
| Max signal | up to 100 mV | [G] |
| Stages | 3 x Zaber X-LSM200A, serials X=62803, Y=62802, Z=62801; FTDI port by-id path | [tct hardware.md] |
| Stage limits | operational X 139-171, Y 105-125, Z 0-168.5 mm; readback tolerance 0.005 mm; settle 0.1 s (X,Y), 0.25 s (Z); machine Z increases toward the sensor | [tct cronus_zaber_motion_safety.json, coordinate_system.md] |
| HV | CAEN DT5519EN, negative, sensor on native channel 0; ASCII over USB serial 9600 8N1 | [tct caen_dt55xxe.md] |
| Thermometer | none yet; added later | [G] |
| DAQ PC | Fedora DAQ machine; may install software; pyvisa allowed, must be tested | [G] |
| Waveforms per point | 50 | [G] |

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
  The run refuses to start if they differ from the run config. The code itself sends no setting command except waveform transfer format/source.
- Proposed vertical setup for <=100 mV negative pulses: Ch2-4 at 20 mV/div (8 div = 160 mV), offset so the
  baseline sits near the top of the screen; Ch1 kept as in tct (1 V/div). One 8-bit step = 0.63 mV [R: D2]. Confirm on a pedestal run and a max-signal point; **operator confirms the final numbers**.
- Transfer format **BYTE** (the ADC has 8 bits; WORD only pads them [R: D3]) halves the transfer size.
- Points mode: compare NORMAL (1000 interpolated points / 100 ns) with RAW (real 0.5 ns samples) in test T2 and pick one; store the preamble either way [R: D1].
- Acquisition loop per point: `:DIGitize CHAN1,CHAN2,CHAN3,CHAN4` then for each channel `:WAV:SOUR`, `:WAV:DATA?`; the preamble is read once per point. Commands as used and commissioned in tct (`hardware/agilent/multichannel.py`, `optimized_word.py`), checked against the 7000B Programmer's Guide 9018-06827.
- Flag clipped / hole codes per waveform (code meaning as in tct `binary_encoding.py`).
- Segmented memory check: read `*OPT?` once (read-only). If SGM is present, a later version can grab 50 triggers per transfer.

### 4.2 Stages (zaber-motion)
- Connect, check the 3 serial numbers, homed state, speed/acceleration (read only). Never home automatically.
- `move_to(x, y, z)`: check every target against the operational limits **before** sending, move, wait settle time, read back, refuse to acquire if off by more than 0.005 mm [tct motion_safety.md].
- Z moves: move Z away from the sensor first when going up, last when going down (**OPEN: confirm this order with Grigory**).
- Serpentine XY order to save time [tct].

### 4.3 HV and monitoring (CAEN, read only by default)
- Each point: read VMON and IMON of channel 0, store with the point [R: D5].
- Bias scan: set VSET, switch on, wait for ramp + stable current, using the commissioned commands from tct `hardware/caen/`. Requires an explicit `allow_hv_change=True` in the notebook.
- Temperature: column reserved, filled with NaN until the thermometer exists.

### 4.4 Run types (one notebook each)
| Run | What moves | Typical size |
|---|---|---|
| pedestal | nothing, laser off (or blocked) | 1 point x 500 waveforms |
| focus | one profile axis across a strip edge, at several Z | e.g. 41 points x 10 Z [tct 2026-08-11 run] |
| xy | X and Y grid at fixed Z, serpentine, reference point every N rows | user-defined |
| bias | an xy (or short line) run per HV value | user-defined |

### 4.5 Throughput (estimate, to be measured in T3)
tct reached 6-8 acquisitions/s with 4 channels in WORD [tct, R: D8]; 50 waveforms/point -> 6-8 s/point.
A 1 kHz laser is not the limit; the transfer is. BYTE format and fewer points (RAW mode) should help; measure, don't assume.

## 5. Output storage
- One HDF5 file per run (`h5py`), written point by point and flushed after each point, so a crash loses at most one point.
- Layout:
  - `/codes` uint8 [n_points, 50, 4, n_samples], chunk = 1 point, gzip + shuffle.
  - `/points` table: index, x_mm, y_mm, z_mm (readback), t_start_s, hv_vmon_v, hv_imon_ua, temp_c, n_clipped.
  - `/scale` per channel: y_increment, y_origin, y_reference, x_increment, x_origin (from the preamble; checked unchanged at every point).
  - attrs: run type, config (TOML text), scope settings read back, laser rate/power (typed by operator), git commit, code version, start/end time.
- Voltage = (code - y_reference) * y_increment + y_origin; time = x_origin + i * x_increment (Agilent preamble definition, as in tct).
- Resume: reopen the file, skip points already written.
- Size check: 1 point = 4 x 50 x 1000 B = 200 kB raw before compression (1000-point mode).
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
  T2 waveform truth: compare stored waveforms with the scope screen / a front-panel CSV export of the same trigger; NORMAL vs RAW;
  T3 throughput for 50 waveforms;
  T4 one small 3x3 XY run and read it back;
  T5 pedestal noise at the chosen V/div.

## 8. Analysis (details in ANALYSIS_PLAN.md)
One shared, vectorized `features.py` (baseline in a fixed ns window, noise, amplitude with
parabola fit, CFD times searched backward from the peak, charge, rise time) [R: A1-A7]. Every
notebook reads the feature table. Timing width with a robust Gaussian core and sensor-minus-sensor dt [R: A3, A9].

## 9. Open questions (ask, do not guess)
1. Z move order and safe Z for XY moves (4.2).
2. Laser power setting and how it is recorded (typed by hand vs read from the EGI over USB/RS-232).
3. Final V/div and offset (after T5).
4. Reference point location and revisit interval for drift.
5. HV values, ramp rate and settle time for bias scans; current limit.
6. Run naming and data directory on the DAQ PC.

## 10. Milestones
M1 plan reviewed -> M2 package + offline tests -> M3 hardware check notebooks (Grigory runs) ->
M4 test plan done -> M5 analysis plan + notebooks. Commit after each.
