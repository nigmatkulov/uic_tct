# Test log (hardware tests T0-T7)

Fill one row per run of a test (add rows for repeats). Details of each test: `docs/TEST_PLAN.md`.
Result: PASS / FAIL. "Numbers": the values the notebook prints (see the right-hand column for what to copy).
Everything in this table is empty on purpose: no hardware result is known yet.

| Test | Date | Operator | Result | Numbers to copy | Notes |
|---|---|---|---|---|---|
| T0 offline software | | | | pytest summary line; notebooks 01-04 ran in fake mode | |
| T1 connect, no motion | | | | `*IDN?`, `*OPT?` (SGM present?), stage serials/homed, HV board name | |
| T2 waveform truth | | | | (a) WORD>>8 == BYTE?; fraction of WORD codes multiple of 256 / 16; real bits. (b) points and x_increment * sample_rate for NORMal and RAW. (c) CSV worst difference in codes. (d) holes | decides `format`, `points_mode` |
| T3 speed | | | | acquire(50) s; X step s; hv.read s; write s; per point s; predicted map time | decides XY step, waveform count |
| T4 small real run | | | | max position deviation (mm); flag counts per bit; first-vs-last 10 diff/err per point; reference amplitudes (first, last) | settle time long enough? |
| T5 pedestal noise | | | | noise per strip channel (mV) and ratio to datasheet; baseline (mV); max off-diagonal correlation | decides V/div, offset |
| T6 range and spot | | | | (a) lowest/highest code per strip, max abs signal (mV); (b) edge position, spot sigma +- error (um) | decides XY step in gaps |
| T7 abort and resume | | | | n_points after resume vs planned; duplicate points (none expected) | done during T4 |
