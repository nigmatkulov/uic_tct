# PROMPT: laser data-taking project (written from Grigory's request, 2026-12-14)

You are building a new, small project in `~/work/epic/laser` for taking and analysing
laser (TCT) data on AC-LGAD sensors. Start from scratch. Use the existing `~/work/epic/tct`
project (read-only) only as a reference for the equipment and for what already works, and the
review "TCT review: data taking, analysis, improvement plan"
(https://claude.ai/artifact/8VPSssunvTcWN3zsPja82Q) as the list of known problems to avoid.

## Known facts to start from
- Equipment (from tct): Agilent/Keysight MSO7104B oscilloscope (USBTMC), 3 Zaber X-LSM200A
  stages (X, Y, Z/focus), CAEN DT5519EN HV supply. Laser, LV and amplifier are set by hand.
- Expected maximum sensor signal with the laser: up to 100 mV.
- Anything not written in tct docs/configs, a vendor manual, or told by Grigory is UNKNOWN.

## Rules
1. Data taking must work and the data must be correct (verified, not assumed).
2. Store output correctly; prefer compact files (raw ADC codes + scaling, no duplicated floats).
3. Code is compact, simple, easy for a student to follow, documented and annotated.
4. Never invent facts (commands, limits, rates, geometry, calibrations). Ask Grigory.
5. Model use: simpler/faster models (Sonnet, Haiku) write docs and simple code; Opus 5.5 at
   medium effort does planning, critical reviews, assessments and task generation.
6. Use Context7 for any library API (NumPy, uproot, h5py, pyvisa, zaber-motion, Jupyter...).
7. Commit to the local git repository after each milestone. Push to GitHub only when asked.
8. Never touch real hardware from Claude; Grigory runs hardware steps.

## Steps
1. Create the folder, `git init`, `CLAUDE.md`, this `PROMPT.md`.
2. Ask Grigory the open hardware questions in plain language (laser rate, scope options,
   amplifier, signal polarity, which measurements, output format, DAQ computer, ...).
3. Write `docs/PLAN.md`: data taking, output format, code layout, validation.
4. Run independent reviewers (Opus 5.5, medium effort) on the plan; look for errors and blind spots.
5. Read the reviews, fix the plan, record what changed and why.
6. Build the project as planned.
7. Write a concise test plan (`docs/TEST_PLAN.md`) that runs fast; tests may be Jupyter notebooks.
8. Write an analysis plan (`docs/ANALYSIS_PLAN.md`) and simple, annotated analysis notebooks.
9. Report progress to Grigory at each milestone in short updates; pause when a hardware fact
   is missing.
