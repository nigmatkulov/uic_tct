# Laser panel: operating the PILAS laser (EGI-D2-40)

`notebooks/05b_laser_panel.ipynb` is a small panel for the **operator** of the NKT/Hamamatsu PILAS laser.
It reads the laser state and sets the trigger source, the internal frequency, the tune mode and the tune;
it switches the emission ON and OFF and keeps named **presets**. Nothing else: no CW mode, no trigger level
or edge, and not the controller's own save/load memory. Source: PILAS manual (sample EU), section 3.3 and
chapter 6 "RS232 Commands v1.1.AEe" (USB/FTDI, 19200 baud, 8N1, commands end with CR).

## Safety first
* The PILAS is a **class 3B** laser (manual 1.4.2): certified laser safety glasses; beam enclosed;
  never look into the beam or check the LED by looking into the aperture.
* The emission needs the **interlock** closed (rear 2.5 mm plug). The front ON button and the key switch
  still work without the software.
* Emission ON needs a tick in `arm ON` first (one tick = one ON). Emission OFF works at once.

## Reconnect (lost connection, kernel restart, reboot, code update)
The laser keeps its state when the computer loses the connection: settings and emission stay as they are. Connecting only READS
(version?, mState?, tune?; no set command), so it is always safe to connect again and look:
* **Reconnect** button: closes what is left of the old connection and connects again.
* After a kernel restart, a reboot or `git pull`: run all cells and press **Connect**. The edit boxes are
  filled from the device, so nothing old is written back.
* If the monitor cannot read 3 times in a row, the panel shows **connection LOST** in red and stops
  reading. Check the USB cable, then press **Reconnect**.
* "Could not exclusively lock port": another program or an old notebook kernel still holds the port.
  Restart that kernel (or this one), or find it with `fuser -v /dev/ttyUSB1`.

## One program at a time
The laser port (`/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_AK08HFMS-if00-port0`, now `/dev/ttyUSB1`) can
be open in one program only. **Press Disconnect before every run.** Disconnecting does not change the laser.
The manual also says: connect only one of USB or RS232.

## Step by step
1. Open the notebook, set `USE_FAKE = False` (keep `True` to practise), run all cells, press **Connect**.
2. The top lines show the device information (`version?`) and the state, refreshed every 2 s: emission
   (red background = ON), interlock, trigger source, frequency (and the measured external frequency),
   tune mode and tune, TEC, laser-diode temperature, head temperature.
3. **Change settings**: trigger (internal / external adjustable / external TTL), frequency (number + Hz/kHz/MHz menu;
   internal trigger only, 25 Hz to 40 MHz; presets store Hz), tune mode (auto = factory value, locked; manual), tune [%] in 0.1 % steps.
   Press **Apply**: only changed values are sent, each must be answered "done" and is read back.
   Tune can only be changed in manual mode.
4. **Emission**: tick `arm ON`, press **Emission ON**; the state line turns red and the controller's ON
   button lights. **Emission OFF** stops it.
5. **Presets**: set the laser as you want it, type a name (e.g. `default`, `low_intensity`) and press
   **Save current**: the panel reads the laser and writes `configs/laser_presets.toml`. **Load preset**
   sends a saved preset to the laser (the emission is not changed). Commit the presets file with git.
6. **Before a run**: load the preset of the run, switch the emission on, press **Disconnect**.

## Presets and runs
A preset holds `ts` (trigger source), `f` (internal frequency, Hz), `tm` (tune mode) and `tune` (%).
Each run file names its preset in `[laser] preset = "..."`; without it the run uses **`default`**.
At the start of a run (and on a resume) the run READS the laser and refuses to start if
* the preset does not exist in `configs/laser_presets.toml`,
* the laser differs from the preset (the frequency only counts with the internal trigger), or
* the emission is off.
The data file then stores `laser_preset`, `laser_preset_values`, `laser_state` (the decoded `mState?`)
and `laser_info` (`version?`). The values typed in `[laser]` of the run file (wavelength, ND filter, ...)
are stored as before.

## Tune numbers
`tune?` answers in percent (`tune value: 95.10 %`, lab PC 2026-12-18; `mState?` shows the same as 9510).
`tune=` takes per mille with 4 digits (manual: `tune=0500` = 50.0 %), so the panel sends percent x 10 and
the tune can be set in 0.1 % steps. Presets store percent. Tune 100 % = low pulse amplitude, 0 % = high.

## First check on the real laser
1. Update (`git pull`), restart the kernels. Practise with `USE_FAKE = True`.
2. Real laser, emission off, glasses on. **Connect** only. Check the state line against the controller's
   display (frequency, tune, trigger, interlock) and the device information line.
3. Press **Save current** with the name `default` (the setting used for the runs so far, 1 kHz).
   Until a `default` preset exists, runs refuse to start (they cannot check the laser).
4. Change the tune by one step, **Apply**, check the controller display, **Load preset** `default`.
5. Arm, **Emission ON**, check the ON LED and the sync pulse on the scope; **Emission OFF**.
6. **Disconnect**, then run `00_hardware_check` and a short T4 run: the run must start with the emission
   on and refuse with "laser emission is OFF" when it is off.
Every command and answer is in `output/laser_log/<date>.log`.
