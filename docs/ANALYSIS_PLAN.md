# Analysis plan

Every analysis starts from the raw run file (`storage.read_run`) and the ONE feature function
(`features.pulse_features`). Raw files are never changed; results go to `output/analysis/<date folder>/<run>/`.
Helpers live in `laserdaq/analysis.py`; notebooks in `notebooks/analysis/` hold settings, one call per
step and plots, with text that explains the physics.

## Step A1: feature table (every run)
- Convert codes to volts with each point's own preamble. Time axis in ns.
- Strips (Ch2-4): `polarity = -1`. Laser sync (Ch1): `polarity = +1`, its own windows.
- Windows in ns, chosen once per setup from a signal run (the baseline window lies before the pulse), written to the results.
- Output: `features.h5` with arrays [point, waveform, channel] for every feature + the points table
  + the settings used. All later steps read this table, not the waveforms.
- Quality cuts (recorded, never silent): flags (hole, clip, near rail, stale), sync edge present on Ch1,
  `amp > N x noise` for "signal present" (N = 5, EXAMPLE).

## Step A2: data quality (every run, first look)
- Noise and baseline per channel vs time (pre-pulse window).
- HV: VMON, IMON vs time; any change > tolerance is reported.
- Drift: reference-point amplitude and mean dt vs time. Report the change in % and ps.
  Pass/fail limits are to be agreed with Grigory (OPEN).

## Step A3: focus (focus runs)
- At each Z: mean amplitude vs profile coordinate across a metal edge.
- Fit an error function: amplitude = A/2 * (1 + erf((u - u0)/(sqrt(2) sigma))) + B (or the mirrored edge).
- Focus = Z with the smallest sigma (spot size). Report sigma(Z) with errors. If the minimum is at the
  first or last Z the result is "inconclusive": extend the Z range.
- tct's alternative (largest edge slope) is printed for comparison; both should agree.

## Step A4: XY maps (xy runs)
- Per point: median amplitude per strip, total amplitude, sharing fraction between neighbour
  strips f = A_left / (A_left + A_right), mean CFD time per strip.
- Maps (x, y) of each quantity; profiles across the strips.

## Step A5: position resolution (xy runs, in each gap between two read-out strips)
- Calibrate position vs f on half of the rows (even rows), with a low-order polynomial.
- Apply it to the other half (odd rows): residual = reconstructed - stage position.
- Report residual RMS (and robust core sigma) vs stage position, and the expected value
  from noise propagation: sigma_x = |dx/df| * sigma_f. Laser spot size and stage accuracy are listed
  as systematic limits; they are not subtracted.

## Step A6: time resolution (xy and dedicated high-statistics points)
- dt between a strip and the laser sync (Ch1), and between two strips (no trigger in it).
- Width with a robust Gaussian core (iterative +-2 sigma), with error bars.
- Three-way method at points where two strips see signal: sigma_12^2 = s1^2 + s2^2 etc. ->
  separates the Ch1 term from the strips (assumes uncorrelated noise; checked with the
  correlation of pre-pulse samples, test T5).
- Time walk: dt vs 1/amplitude in equal-statistics bins; correction fitted on calibration rows.
- Jitter estimate noise / slope per waveform, shown next to the measured width.
- Statistics: an rms from N = 50 waveforms has about 10% error; resolution numbers use the
  high-statistics points (>= 500 waveforms) or many points combined after the drift check.
- Wording: laser time resolution has no Landau term; it is not the MIP time resolution.

## Step A7: bias scan (one file per HV value)
- For each HV: median amplitude and charge at the reference point, IMON, sigma_t, sigma_x.
- Up and down passes plotted separately to show drift or hysteresis.
- Temperature: column kept; filled when the thermometer is installed.

## Outputs
`output/analysis/<date folder>/<run>/features.h5`, `summary.json` (numbers with errors and the settings used),
and PDF plots. Final format for long-term analysis (ROOT or HDF5) is still open; only
`read_run` and the feature-table writer need to change.

## Open points for Grigory
1. Signal-present threshold and drift pass/fail limits.
2. ~~Strip pitch / gap layout~~ answered: 500 um pitch, 50 um strip width (set in the A4 settings cell, `PITCH_UM`, `STRIP_WIDTH_UM`). Axis across the strips: `POSITION_AXIS`, believed "x" (CHECK).
3. Which strip pairs to use, and the target precision on sigma_t and sigma_x.
