# laser: data taking and analysis for laser-TCT measurements

A small, student-friendly project: the `laserdaq` package (about 1,300 lines) plus Jupyter notebooks
for AC-LGAD strip sensors with a pulsed NKT PILAS laser, an Agilent MSO7104B scope, three Zaber stages
and a CAEN DT5519EN HV supply. Paths in the notebooks are relative to this folder.

Documents: [plan](docs/PLAN.md), [test plan](docs/TEST_PLAN.md), [analysis plan](docs/ANALYSIS_PLAN.md),
[student guide (step by step, with figures)](docs/STUDENT_GUIDE.md), [measurement guide](docs/MEASUREMENT_GUIDE.md),
[test log](docs/test_log.md), [next steps](docs/NEXT_STEPS.md), [review 2026-12-15](docs/REVIEW_2026-12-15_blind_spots.md).

## Status (2026-12-17)
Hardware tests T1-T8 done, strip map, focus (Z 157.07, spot sigma 3.2 um) and backlash done. Timing runs use the
NORMal scope transfer mode (T8). XY scan in NORMal analysed: position resolution 30.6 um, time resolution
t1 85.7 ps and tx 69.8 ps (A7, slide-9 method). **New students: start with the [student guide](docs/STUDENT_GUIDE.md).**
Where we stopped and what is next: [docs/NEXT_STEPS.md](docs/NEXT_STEPS.md).

## Sensor under test
AC-LGAD strips, pitch 500 um (centre to centre), metal strip width 50 um, so a 450 um gap between strips.
These numbers live in the analysis settings (`PITCH_UM`, `STRIP_WIDTH_UM`, `POSITION_AXIS` in A4), not in the DAQ code:
change them there for another sensor.
Strips 1 cm long, in 2 rows; the sensor is a bit over 2 cm long [Grigory]. It sits on a 16-channel readout board,
the laser comes from the top through the focusing optics:

![sensor on the readout board under the laser optics](docs/img/setup_sensor.jpg)

## Install (once per computer, in a virtual environment)

> **macOS (zsh) users:** zsh does not treat `# ...` as a comment when you paste commands, so the
> comments in the commands below cause errors. Run `setopt interactivecomments` first (or add it to `~/.zshrc`).

A virtual environment (`.venv/`) is a private Python installation inside this folder, so the
packages of this project do not mix with the system ones. It is ignored by git.

**1. Check Python** (3.11 to 3.14; 3.11 or newer is needed for `tomllib`):
```
python3 --version
```
Use Python 3.11 to 3.14. h5py (the HDF5 library) has ready-made wheels only up to 3.14
(h5py 3.16, checked Dec 2026). With a newer Python, e.g. 3.15, pip tries to compile h5py and
fails with "pkg-config probably not installed". Fix: make the venv with an older Python, e.g.
`brew install python@3.13` and then `python3.13 -m venv .venv` in step 2.
(Advanced alternative: `brew install pkg-config hdf5` and install with `HDF5_DIR=$(brew --prefix hdf5)`.)

**2. Create and activate the environment** (from the project folder):
```
cd ~/work/epic/laser          # or wherever the project is
python3 -m venv .venv
source .venv/bin/activate     # the prompt now starts with (.venv)
python -m pip install --upgrade pip
```
Activate it again (`source .venv/bin/activate`) in every new terminal; `deactivate` leaves it.

**3. Install the project** (editable: code changes take effect without reinstalling):
```
python -m pip install -e '.[lab,notebook,dev]'   # DAQ PC: everything
python -m pip install -e '.[notebook,dev]'       # laptop, analysis only (no instrument libraries)
```
`lab` = instrument libraries (pyvisa, pyvisa-py, pyusb, zaber-motion, pyserial),
`notebook` = Jupyter, matplotlib, scipy, mplhep (CMS plot style), `dev` = pytest.

**Plot style (mplhep).** All notebooks draw in the CMS style of [mplhep](https://mplhep.readthedocs.io), each panel
6 x 6 inches, with "ePIC Laser TCT" above it (`laserdaq/plotting.py`). mplhep comes with the `notebook` extra above.
In an environment that was installed before this change, add it with
```
python -m pip install 'mplhep>=1.4'
python -c "import mplhep; print(mplhep.__version__)"     # check: 1.4 or newer
```

**4. Make the environment visible in Jupyter:**
```
python -m ipykernel install --user --name laser --display-name "Python (laser)"
jupyter lab                    # then choose the kernel "Python (laser)" in every notebook
```

**5. Check the scope connection (DAQ PC only, nothing changes on the scope):**
```
pyvisa-info                    # shows which VISA backend pyvisa found
python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```
pyvisa uses a vendor VISA library (Keysight IO Libraries, NI-VISA) if one is installed, otherwise
the pure-Python `pyvisa-py` backend ([pyvisa docs](https://pyvisa.readthedocs.io/en/latest/introduction/configuring.html)).
`pyvisa-py` talks to USB through `pyusb`, which needs the system libusb library and permission to
open the USB device. The tct udev rule only covers the `/dev/usbtmc0` node, so if the scope is not
listed, the USB permission is the first thing to check (test T1). If pyvisa cannot reach the
scope at all, the direct `/dev/usbtmc0` transport of tct can be copied into `scope.py` (not done yet).

**"ValueError: No device found" when the scope is opened (Linux).** pyvisa-py opens the scope through
libusb (`/dev/bus/usb/...`), not through `/dev/usbtmc0`. The tct udev rule only opens `/dev/usbtmc0`
to the `dialout` group, so libusb cannot read the scope's serial number and pyvisa-py finds no device.
Check: `sudo .venv/bin/python -c "import pyvisa; print(pyvisa.ResourceManager('@py').list_resources())"`.
If the scope is listed as root but not as you, it is this permission. Fix (once, as root), file
`/etc/udev/rules.d/99-keysight-mso7104b-usb.rules` with one line:
```
SUBSYSTEM=="usb", ATTRS{idVendor}=="0957", ATTRS{idProduct}=="175d", GROUP="dialout", MODE="0660"
```
then `sudo udevadm control --reload-rules && sudo udevadm trigger`, unplug and replug the scope USB cable,
and check that you are in `dialout` (`id`). Fedora also needs the libusb package (`sudo dnf install libusb1`).

## Run the tests (no hardware needed)
```
python -m pytest -q
```

## Measuring a new sensor
First steps for a new sensor (mount, find the strips and the scan region, focus, backlash): `docs/MEASUREMENT_GUIDE.md`.
XY scan and analysis step by step, with the settings to type and the plots you should see: `docs/STUDENT_GUIDE.md`.

## Notebooks (run them in this order)
| Notebook | What it does | Run file |
|---|---|---|
| `notebooks/00_hardware_check.ipynb` | Reads scope settings, `*OPT?`, stage positions and HV status of the REAL instruments. Nothing moves, no HV change. | none |
| `notebooks/01_pedestal.ipynb` | Optional (not needed now): run with no light on the sensor. Noise is taken from the pre-pulse window of every waveform instead. | `configs/runs/pedestal_example.toml` |
| `notebooks/02_focus_scan.ipynb` | Line across a metal strip at several Z. | `configs/runs/focus_lab.toml` (lab sensor) |
| `notebooks/03_xy_scan.ipynb` | XY grid at fixed Z with reference points; live 2 x 2 amplitude maps. | `configs/runs/xy_lab_normal.toml` (lab sensor, NORMal transfer for timing); `xy_lab.toml` = RAW |
| `notebooks/03b_monitor.ipynb` | Read-only online monitor of a running scan (maps, reference point). | none |
| `notebooks/04_bias_scan.ipynb` | One XY scan per HV value (up-down order). | `configs/runs/bias_example.toml` |
| `notebooks/05b_laser_panel.ipynb` | Operator panel for the PILAS laser: state, trigger/frequency/tune, emission ON/OFF, presets that runs check ([instructions](docs/LASER_PANEL.md)). Disconnect before a run. | none |
| `notebooks/05_hv_panel.ipynb` | Operator panel for the CAEN supply: read 4 channels, set VSET/ISET/ramps, ON/OFF ([instructions](docs/HV_PANEL.md)). Disconnect before a run. | none |

Notebooks 01-04 start with `USE_FAKE = True`: they run on fake instruments, so you can practise anywhere.
Set `USE_FAKE = False` only on the DAQ PC, after reading the safety rules below.
All values marked `EXAMPLE` or `CHECK` in the run files are placeholders: replace them before a real run.
Copy a run file and edit the copy for each measurement.

Hardware tests (see the test plan): T1 is notebook 00, then `notebooks/tests/T2_...` to `T6_...`; T7 (abort and resume) is done during the T4 run.
`notebooks/tests/T8_trigger_phase.ipynb` checks whether the scope gives the trigger position inside a sample (XORigin; review 2026-12-15).
Timing options of all analysis notebooks: `TIMING` in the settings cell (CFD level from `amp_fit`, optional upsampling, fixed Ch1 threshold); each choice gets its own feature file.
Analysis (see the analysis plan): `notebooks/analysis/A0_line_profile.ipynb` (strip map, scan region and spot size
from the metal dip of a line scan), then `A1_feature_table.ipynb` (always first for the others) to `A6_bias_scan.ipynb`;
`A7_results.ipynb` makes the plots for presenting an XY scan (leading/subleading amplitudes, times and resolution vs position and amplitude; PNGs in the results folder).

**Only three strips are read (scope ch2-ch4).** Every run file has `[scan] region_mm`; the stages refuse any point
outside it, before the first move. Get the region from A0 (outer edges of the outer read-out strips).
The analysis notebooks make their own fake data when `MAKE_FAKE_DATA = True`.

## Update the code (lab PC)
```bash
cd ~/work/uic_tct && git checkout -- notebooks && git pull
```
Then restart the kernel of every open notebook (Kernel -> Restart Kernel): a running kernel keeps the old
`laserdaq` code (error like `module 'laserdaq.analysis' has no attribute ...`).

## Where the data go
`output/<date>/<run name>/<run name>.h5`, one HDF5 file per run (notebook 04: one file per HV value, with the voltage in the name).
`output/` is ignored by git. Runs are never overwritten. See the student guide for the file layout.

## Convert a run to ROOT (optional)
The .h5 file is the master copy. For analysis in ROOT, convert it (no ROOT installation needed for the conversion):
```bash
pip install -e '.[root]'                                   # uproot + zstandard, once
python -m laserdaq.to_root output/2026-12-15/xy_lab/xy_lab.h5 --features   # -> xy_lab.root next to it
```
Tree `Events`: one entry per waveform with `point`, `wf`, `kind`, positions, `t_s`, HV, `flags[4]`, `Time[n]` (ns; n = 200 in RAW, 1000 in NORMal),
`Channel1..4[n]` (V) and `RawChannel1..4[n]` (codes); with `--features` also `amp_mv[4]`, `baseline_mv[4]`,
`noise_mv[4]`, `t_peak_ns[4]` (strips only). Tree `Points`: one entry per point. `RunInfo/`: configs and settings as text.
Layout follows the tct `Events` model, but with plain branches (no custom classes to compile). Example in ROOT:
`Events->Draw("Channel4*1e3:Time", "point==10 && wf==0", "l")`.

## Safety rules (in the spirit of the laserdaq docstrings)
* Stages: the code never homes; every target is checked against machine AND operational limits (valid only for the sensor/holder
  installed when they were measured, CHECK for a new one). Machine Z increases toward the sensor. On Ctrl-C or any error the stages are stopped.
* HV: the data-taking code is READ ONLY; it never sends a set command and never ramps down. The operator sets and switches
  the HV by hand with the HV panel (`notebooks/05_hv_panel.ipynb`, `docs/HV_PANEL.md`), which must be disconnected during a run.
  Every point checks current, alarm bits, ON state and VMON = VSET, and stops the run (stages stopped, HV untouched) on a problem.
* Scope: the settings are made on the front panel; the code only reads them back and refuses to start if they differ from `[scope.expected]`.
* Laser: class 3B, glasses. The run only READS the laser and refuses to start if it differs from the run's preset
  (`[laser] preset`, default "default", saved in the laser panel) or the emission is off. Disconnect the laser panel before a run.
* Pedestal runs: the beam must be BLOCKED while the laser keeps firing (so that the scope still triggers).
* The CAEN serial port is exclusive: press Disconnect in the HV panel and close any other program using it before a run.
* A data file being written is locked: copy it before opening it elsewhere.
