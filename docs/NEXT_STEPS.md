# Where we stopped (2026-12-17) and what to do next

## Done (details in docs/test_log.md)
* Hardware tests T1-T7 PASS; strip map and scan region (A0); focus Z 157.07 mm, spot sigma 3.2 um (A3); backlash
  (overshoot 0.05 mm kept).
* T8 (2026-12-15): RAW transfer gives one-sample jumps of the strip times; NORMal follows the trigger. Timing runs use
  NORMal: `configs/runs/xy_lab_normal.toml`.
* XY scan in NORMal (2026-12-15, 1062 points, 44.5 min, HV 185.1 V, 0.93-0.94 uA), analysed 2026-12-17:
  * A2: noise 1.5-1.7 mV, reference amplitude within 1.8%, time drift at most 19 ps.
  * A4: position resolution 30.6 +- 0.3 um in the ch3-ch4 gap; tilt -3.8 +- 6.5 mrad (none seen).
  * A5: Ch1 about 18 ps; transverse delay about 1.1 ps/um per strip; walk inside points small.
  * A7: t1 85.7 +- 0.7 ps, tx 69.8 +- 0.5 ps (slide-9 method, odd rows); noise limited (no amplifier).
* Student guide rewritten step by step with figures (`docs/STUDENT_GUIDE.md`).

## Next (needs answers from Grigory first)
1. **Bias scan** (`notebooks/04_bias_scan.ipynb`, A6): which HV values, and the safe maximum voltage and current.
   HV is set by the operator, never by the code.
2. **Laser intensity scan** (MIP-like signals): how the PILAS intensity is set and read (tune %, ND filters).
3. Open facts: laser wavelength (1054 or 1064 nm), temperature sensor, termination of the unread strips, the
   TO FILL items of `docs/MEASUREMENT_GUIDE.md` (parking position, mounting and ESD, finding a strip on a new sensor).
4. Optional check: the t1 histogram of A7 shows a slight comb at 12.5 ps; check BYTE against WORD in NORMal mode (T2).

## Before starting
* Mac: `cd ~/work/epic/laser && git push`. Lab PC: `cd ~/work/uic_tct && git checkout -- notebooks && git pull`,
  restart the kernels, type the settings again (student guide, Steps 4-9).
* Shut down every other notebook kernel that uses the instruments.
