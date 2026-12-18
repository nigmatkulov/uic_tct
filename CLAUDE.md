# CLAUDE.md

Guidance for Claude Code in this repository.

## What this project is
`laser`: small, student-friendly data taking and analysis for laser (TCT) measurements of
AC-LGAD sensors. Started 2026-12-14 from scratch. The older `../tct` project is a read-only
reference for equipment and lessons learned; do not copy its size or complexity.
See `PROMPT.md` for the task and `docs/PLAN.md` for the current plan.

## Equipment (from ../tct docs; confirm anything else with the user)
- Oscilloscope: Agilent/Keysight InfiniiVision MSO7104B, USBTMC.
- Stages: 3 x Zaber X-LSM200A (X, Y, Z = focus), one daisy chain, FTDI serial.
- HV: CAEN DT5519EN (negative polarity).
- Laser, LV and amplifier settings are set by hand and written to run metadata.
- Expected maximum laser signal: up to 100 mV.

## Environment
- Python >= 3.11 in a virtual environment `.venv/` (git-ignored); setup steps in README.md.
- `.venv/bin/python -m pip install -e '.[lab,notebook,dev]'` (DAQ PC) or `'.[notebook,dev]'` (analysis only).
- Tests: `.venv/bin/python -m pytest -q` (offline, fake instruments, ~30 s).
- Notebooks default to fake instruments (`USE_FAKE = True` / `MAKE_FAKE_DATA = True`).

## Hard rules
- Never invent hardware commands, limits, rates, geometry or calibration values. Cite a tct doc,
  vendor manual, captured evidence, or the user's answer. If missing: ask the user.
- Claude never connects to, moves or reconfigures real hardware. The user runs hardware steps.
- HV is set by the operator only: `hv.py` stays read-only (no SET commands). The only write path is the
  operator's HV panel (`hv_control.py`, `hv_panel.py`, `notebooks/05_hv_panel.ipynb`), where a person presses
  every button. Data-taking code never imports `hv_control`.
- Laser: the same split. `laser.Laser` is read-only (runs check it against a preset); `laser.LaserControl`
  (set commands, emission) is used only by the operator's laser panel (`05b_laser_panel.ipynb`).
- Never modify measurement files. Analysis writes new files in a new directory.
- Commit locally after each milestone. Push to origin (private GitHub repo nigmatkulov/uic_tct) only when Grigory asks.

## Style
- Audience is students: short functions, vectorized NumPy, comments that explain the physics.
- Units in names (`_s`, `_ns`, `_v`, `_mv`, `_mm`). Windows in ns, not record fractions.
- One shared pulse-feature function used by every analysis.
- Notebooks hold configuration, one call per step, and plots; logic lives in the package.
- Use Context7 for library APIs before writing code that uses them.

## Models
Docs and simple code: Sonnet or Haiku subagents. Planning, reviews, assessments, task lists:
Opus 5.5 at medium effort.
