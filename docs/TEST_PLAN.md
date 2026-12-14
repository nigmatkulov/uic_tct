# Test plan (fast checks before real data taking)

Goal: show that the data are correct and complete, in about **1.5 hours of lab time**.
Run the tests in order; stop at the first FAIL and fix it. Record each result (date, PASS/FAIL,
numbers) in `docs/test_log.md`. Notebooks are in `notebooks/tests/`.

| # | What | Where | Time | PASS when |
|---|---|---|---|---|
| T0 | Offline software | `python -m pytest -q`, then notebooks 01-04 with `USE_FAKE = True` | 2 min, no lab | all tests pass (incl. kill -9 + resume), notebooks run |
| T1 | Connect, no motion | `notebooks/00_hardware_check.ipynb` | 5 min | scope `*IDN?` = MSO7104B / MY50341032; `*OPT?` recorded (SGM present?); stages found by serial and homed; HV board DT5519E answers; settings table copied into the run file |
| T2 | Waveform truth | `tests/T2_waveform_truth.ipynb` | 15 min | (a) the same trigger read as BYTE and as WORD agrees: `WORD >> 8 == BYTE` (and we learn whether WORD carries extra bits); (b) NORMal vs RAW: number of points and `x_increment * sample_rate` recorded; (c) one stopped acquisition saved as CSV on the scope front panel matches our decoded volts within 1 code; (d) no hole codes |
| T3 | Speed | `tests/T3_throughput.ipynb` | 5 min | time for 50 waveforms, one X/Y step, one HV read and one file write are printed; full-run time for the planned XY map is predicted |
| T4 | Small real run + backlash | `tests/T4_small_run.ipynb` | 15 min | 3 x 3 XY grid + reference point: file reads back, read-back positions within 0.005 mm, no clipped/stale flags, amplitude of the first 10 vs last 10 waveforms of each point agree within their errors (settle time long enough), reference point repeats; an edge scanned forward and backward, without and with overshoot: the edge shift is the backlash and decides `approach_overshoot_mm` |
| T5 | Pedestal | `notebooks/01_pedestal.ipynb` + `tests/T5_noise.ipynb` | 5 min | beam blocked, triggers keep coming; noise per strip channel printed (datasheet: about 1 mV rms at 20 mV/div); channel-to-channel noise correlation matrix printed; no clipping |
| T6 | Signal range and spot | `tests/T6_range_and_spot.ipynb` | 15 min | at the strongest point (and highest planned HV) the pulse stays inside the screen (no clip, not within 2 codes of the rail); an edge scan across a metal edge is fitted with an error function: spot sigma recorded |
| T7 | Abort and resume | during T4: press Stop (Ctrl-C) once mid-run, then resume | 5 min | stages stop, file still opens, resume finishes the same point list, no point twice |

What is not tested here (later, with the analysis): time and position resolution numbers, drift
over many hours, temperature dependence.

## Decisions taken from the tests
- T2 decides `format` (BYTE/WORD) and `points_mode` (NORMal/RAW) in every run file.
- T5/T6 decide V/div and offset (pulse as large as possible without clipping) and fill
  [scope.expected].
- T3 decides the XY step and waveform count that fit in the available time.
- T6 gives the spot size: the XY step in the strip gaps should be no larger than it.
