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
| T2 waveform truth | 2026-12-14 | Grigory | FAIL (check too strict, fixed) | (a) 34 of 4000 samples: BYTE != WORD>>8 (old exact check; differences not printed); WORD: 0.066 multiples of 256, 1.000 multiples of 16 -> about 12 real bits. (b) NORMal 1000 pts, x_inc 1e-10 s, x_inc*srate 0.2 (interpolated); RAW 200 pts, x_inc 5e-10 s, x_inc*srate 1. (c) skipped. (d) 0 holes, 0 clipped | Decided: format WORD, points_mode RAW. Re-run with the new +-1 check. Strips showed no clear laser pulse in this single trigger |
| T3 speed | | | | acquire(50) s; X step s; hv.read s; write s; per point s; predicted map time | decides XY step, waveform count |
| T4 small real run | | | | max position deviation (mm); flag counts per bit; first-vs-last 10 diff/err per point; reference amplitudes (first, last) | settle time long enough? |
| T5 pedestal noise | | | | noise per strip channel (mV) and ratio to datasheet; baseline (mV); max off-diagonal correlation | decides V/div, offset |
| T6 range and spot | | | | (a) lowest/highest code per strip, max abs signal (mV); (b) edge position, spot sigma +- error (um) | decides XY step in gaps |
| T7 abort and resume | | | | n_points after resume vs planned; duplicate points (none expected) | done during T4 |
