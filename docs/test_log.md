# Test log (hardware tests T0-T7)

Fill one row per run of a test (add rows for repeats). Details of each test: `docs/TEST_PLAN.md`.
Result: PASS / FAIL. "Numbers": the values the notebook prints (see the right-hand column for what to copy).
Template rows first; filled rows below each template.

| Test | Date | Operator | Result | Numbers to copy | Notes |
|---|---|---|---|---|---|
| T0 offline software | | | | pytest summary line; notebooks 01-04 ran in fake mode | |
| T1 connect, no motion | | | | `*IDN?`, `*OPT?` (SGM present?), stage serials/homed, HV board name | |
| T1 connect, no motion | 2026-12-14 | Grigory | PASS | IDN AGILENT TECHNOLOGIES,MSO7104B,MY50341032,06.17.0001; *OPT? ...,MSO,mem8M,...,MST,E00 (no SGM); stages at (156.995, 112.250, 157.070) mm, inside limits; HV VSET 185.0 V, VMON 185.05 V, IMON 0.772 uA, STAT 1, alarm 0, no problems | lab PC (Fedora, Python 3.14). Needed: udev rule for USB 0957:175d (README). Scope settings copied to [scope.expected]; ch2-4 offset set to -60 mV on the front panel |
| T2 waveform truth | | | | (a) WORD>>8 == BYTE?; fraction of WORD codes multiple of 256 / 16; real bits. (b) points and x_increment * sample_rate for NORMal and RAW. (c) CSV worst difference in codes. (d) holes | decides `format`, `points_mode` |
| T2 waveform truth | 2026-12-14 | Grigory | FAIL (check too strict, fixed) | (a) 34 of 4000 samples: BYTE != WORD>>8 (old exact check; differences not printed); WORD: 0.066 multiples of 256, 1.000 multiples of 16 -> about 12 real bits. (b) NORMal 1000 pts, x_inc 1e-10 s, x_inc*srate 0.2 (interpolated); RAW 200 pts, x_inc 5e-10 s, x_inc*srate 1. (c) skipped. (d) 0 holes, 0 clipped | First decision WORD + RAW (12 bits seen in NORMal were interpolation). Re-run with the new +-1 check. Strips showed no clear laser pulse in this single trigger |
| T2 waveform truth (re-run, RAW) | 2026-12-14 | Grigory | PASS | (a) differences {0: 800}: BYTE == WORD>>8 for all samples; in RAW all WORD codes are multiples of 256 -> 8 real bits. (b) as before: NORMal 1000 pts (x_inc*srate 0.2), RAW 200 pts (1). (c) skipped. (d) 0 holes, flags 0. Mean of 50: baselines +1.9/+1.9/+2.5 mV (ch2/3/4); ch4 pulse -8.8 mV at 50.5 ns (about -11 mV below baseline), about 1 ns wide; ch3 small dip at the same time | Decided: format BYTE, points_mode RAW (200 samples, 0.5 ns). Baseline offset is removed per waveform by the pre-pulse window. Pulse covers only 2-3 samples at 2 GSa/s: keep in mind for timing |
| T3 speed | | | | acquire(50) s; X step s; hv.read s; write s; per point s; predicted map time | decides XY step, waveform count |
| T3 speed | 2026-12-14 | Grigory | PASS | acquire(50) 1.12 s (44.7 acq/s, about 22 ms per trigger); X step 0.5 mm 1.18 s incl. settle + read-back; hv.read 0.050 s; write 0.028 s; per point 2.38 s; example map 871 points -> 35 min | Limit is per-trigger transfer over USB (no segmented memory): 4.5% of the 1 kHz laser pulses are recorded. 500 waveforms would be about 11 s per point |
| T4 small real run | | | | max position deviation (mm); flag counts per bit; first-vs-last 10 diff/err per point; reference amplitudes (first, last) | settle time long enough? |
| T5 pedestal noise | | | | noise per strip channel (mV) and ratio to datasheet; baseline (mV); max off-diagonal correlation | decides V/div, offset |
| T6 range and spot | | | | (a) lowest/highest code per strip, max abs signal (mV); (b) edge position, spot sigma +- error (um) | decides XY step in gaps |
| T7 abort and resume | | | | n_points after resume vs planned; duplicate points (none expected) | done during T4 |
