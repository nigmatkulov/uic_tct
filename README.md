# laser_nb: notebooks and docs for laser-TCT data taking

Student-friendly Jupyter notebooks for the small `laserdaq` package (AC-LGAD strip sensors, pulsed NKT PILAS laser,
Agilent MSO7104B scope, three Zaber stages, CAEN DT5519EN HV). The notebooks only use functions that exist in `laserdaq`.
These files are meant to be merged into the project folder that holds `laserdaq/`, `configs/lab.toml`
and `configs/runs/xy_example.toml` (the notebooks use paths relative to that folder).
Plan and background: [docs/PLAN.md](docs/PLAN.md). For students: [docs/STUDENT_GUIDE.md](docs/STUDENT_GUIDE.md).

## Install
```
python -m pip install -e '.[lab,notebook,dev]'
```
`lab` = the instrument libraries (only needed on the DAQ PC), `notebook` = Jupyter and matplotlib, `dev` = pytest.

## Run the tests (no hardware needed)
```
python -m pytest -q
```

## Notebooks (run them in this order)
| Notebook | What it does | Run file |
|---|---|---|
| `notebooks/00_hardware_check.ipynb` | Reads scope settings, `*OPT?`, stage positions and HV status of the REAL instruments. Nothing moves, no HV change. | none |
| `notebooks/01_pedestal.ipynb` | Laser firing, beam BLOCKED: noise per channel. | `configs/runs/pedestal_example.toml` |
| `notebooks/02_focus_scan.ipynb` | Profile across a strip edge at several Z. | `configs/runs/focus_example.toml` |
| `notebooks/03_xy_scan.ipynb` | XY grid at fixed Z with reference points. | `configs/runs/xy_example.toml` |
| `notebooks/04_bias_scan.ipynb` | One XY scan per HV value (up-down order). | `configs/runs/bias_example.toml` |

Notebooks 01-04 start with `USE_FAKE = True`: they run on fake instruments, so you can practise anywhere.
Set `USE_FAKE = False` only on the DAQ PC, after reading the safety rules below.
All values marked `EXAMPLE` or `CHECK` in the run files are placeholders: replace them before a real run.
Copy a run file and edit the copy for each measurement.

## Where the data go
`output/<date>/<run name>/<run name>.h5`, one HDF5 file per run (notebook 04: one file per HV value, with the voltage in the name).
`output/` is ignored by git. Runs are never overwritten. See the student guide for the file layout.

## Safety rules (in the spirit of the laserdaq docstrings)
* Stages: the code never homes; every target is checked against machine AND operational limits (valid only for the sensor/holder
  installed when they were measured, CHECK for a new one). Machine Z increases toward the sensor. On Ctrl-C or any error the stages are stopped.
* HV: the code never switches a channel ON. Voltage changes need `allow_change=True` (notebook 04: `ALLOW_HV_CHANGE`, default False), the channel
  already ON and a value below `max_voltage_v`. Every point checks the current and the alarm bits and aborts the run on a problem.
  Shutdown (`hv.ramp_down_and_off()`) is a decision of the operator and is only offered as a commented line.
* Scope: the settings are made on the front panel; the code only reads them back and refuses to start if they differ from `[scope.expected]`.
* Pedestal runs: the beam must be BLOCKED while the laser keeps firing (so that the scope still triggers).
* The CAEN serial port is exclusive: close any other program using it before a run.
* A data file being written is locked: copy it before opening it elsewhere.
