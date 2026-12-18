# HV panel: operating the CAEN DT5519EN

`notebooks/05_hv_panel.ipynb` is a small panel for the **operator** of the 4-channel CAEN DT5519EN
(negative polarity, 500 V / 3 mA per channel). It reads all four channels and lets you set the voltage,
the current limit, the ramp rates and the current-monitor range, and switch channels ON and OFF.
Nothing else: trip time and power-down mode are shown but not changed, and group commands, EEPROM
and firmware are not offered. Source: CAEN DT55xxE manual rev. 15, section 5 (commands) and the tct
commissioning notes (`../tct/docs/caen_dt55xxe.md`).

The data-taking notebooks never change the HV. They only read it at every point.

## Safety first
* HV outputs can be lethal (manual). **Never connect or disconnect an HV cable while the supply is
  switched on**: switch it off at the rear and wait at least 30 s.
* Interlock and the rear power switch work without the software.
* The sensor is on **channel 0** (native CAEN numbering 0-3, as in tct). Know what is connected to a
  channel before you switch it on.
* `MAX_VSET_V` in the settings cell is the highest VSET the panel accepts. It is an EXAMPLE (200 V):
  set it to the safe maximum of the sensor under test.

## Current-monitor range: LOW or HIGH
The supply measures IMON in one of two ranges (manual p. 8, DT5519E):

| Range | IMON full scale | IMON resolution |
|---|---|---|
| LOW | 300 uA | 1 nA |
| HIGH | 3 mA | 10 nA |

In LOW an overcurrent is reported above the LOW full scale. **Use LOW** (decided 2026-12-17): the
sensor draws about 1 uA, so LOW measures it 10 times finer; tct also used LOW. ISET must fit the range:
the panel refuses LOW with an ISET above the LOW maximum (lower ISET in the same Apply).
tct once saw the supply change LOW to HIGH by itself after a settings write: check the range in the
settings line after every Apply.

## Reconnect (lost connection, kernel restart, reboot, code update)
The supply keeps its state when the computer loses the connection: voltages, current limits, ramps and ON/OFF stay as they are. Connecting only READS
(board name, serial, ranges and settings; no SET command), so it is always safe to connect again and look:
* **Reconnect** button: closes what is left of the old connection and connects again.
* After a kernel restart, a reboot or `git pull`: run all cells and press **Connect**. The edit boxes are
  filled from the device, so nothing old is written back.
* If the monitor cannot read 3 times in a row, the panel shows **connection LOST** in red and stops
  reading. Check the USB cable, then press **Reconnect**.
* "Could not exclusively lock port": another program or an old notebook kernel still holds the port.
  Restart that kernel (or this one), or find it with `fuser -v /dev/ttyACM0`.

## One program at a time
The USB port (`/dev/serial/by-id/usb-CAEN_SPA._DT55XXE_4_CH_HV_POWER_SUPPLY-if00`, now `/dev/ttyACM0`)
can be open in only one program. While the panel is connected:
* a run (03, 04, T-notebooks) or `00_hardware_check` cannot open the HV and stops with
  "cannot open the HV port ... Is it open in another notebook?";
* the tct CAEN panel and CAEN GECO cannot use the supply either.

So: **press Disconnect before every run.** Disconnecting closes the port only; the outputs stay as
they are. Who has the port open: `fuser -v /dev/ttyACM0`.

## Step by step
1. Open `notebooks/05_hv_panel.ipynb`. In the settings cell set `USE_FAKE = False` (keep `True` to
   practise on a simulated supply) and `MAX_VSET_V`. Run all cells.
2. Press **Connect**. The top line shows the board (DT5519E, serial, firmware), the interlock state and the
   board alarm. One column per channel shows:
   * the status box: grey OFF, orange RAMP UP/DOWN, green ON, red for an alarm (OVC, TRIP, ...);
   * VMON and IMON, refreshed every `POLL_S` seconds;
   * a line with the values stored in the supply (VSET, ISET, ramps, trip, power-down, current range, polarity);
   * edit boxes for VSET, ISET, ramp up, ramp down and the current range (LOW/HIGH), filled with the
     values read at Connect.
3. **Change a value**: type the new VSET, ISET, ramp up or ramp down, or choose the range, then press
   **Apply** of that channel. Only the changed values are written: range, current limit and ramps first,
   voltage last. Each one is
   read back and printed in the message area (`VSET: 150.0 -> 185.0 (read back 185.00)`). A value
   outside the limits is refused and **nothing** is written (`NOT written: ...`). If the channel is ON,
   a new VSET ramps the output at the ramp rate.
4. **Switch ON**: tick `arm ON` of the channel, then press **ON**. One tick = one ON. ON is refused if the
   board or the channel shows an alarm, or if VSET is above `MAX_VSET_V`. Watch the status box go orange
   (RAMP UP) and then green (ON), and VMON reach VSET.
5. **Switch OFF**: **OFF** of a channel, or **ALL OFF** for every channel (sent one channel at a time).
   No arm tick needed. The output ramps down at the ramp-down rate.
6. **After a trip**: the channel switched itself off (status TRIP/KILL, red). Find the cause first (current
   too high? cable?). Then tick `arm` next to **Clear alarm**, press it, and switch ON again.
7. **Before a run**: press **Disconnect** (or run the last cell).

## What is written to disk (`output/hv_log/`)
* `<date>.log` (text): every SET command and the supply's answer, Connect and Disconnect.
* `hv.sqlite3` (one file for all days, SQLite3, part of Python): table `hv`, one row per channel and
  reading with `time_s` (Unix time), `channel`, `vmon_v`, `imon_ua`, `stat`. A reading every
  `RECORD_EVERY_S` seconds (10 s) and at once when a status changes (ON, ramp, trip).
  Plot it with the last cell of the notebook (`plot_record`).
* **Link to a run**: the points of a run store `t_start_s` and `t_end_s` in the same Unix time, so
  ```python
  from laserdaq import storage
  from laserdaq.hv_control import read_record
  r = storage.read_run(RUN_FILE, load_codes=False)
  hv = read_record("output/hv_log/hv.sqlite3", channel=0,
                   t0_s=r["points"]["t_start_s"][0], t1_s=r["points"]["t_end_s"][-1])
  ```
  gives VMON and IMON from the panel in that time range. The panel must be disconnected during a run,
  so the record has a gap there; the run file itself stores VSET, VMON, IMON and STAT at every point.

## First check on the real supply (once, after installing)
1. Update and install: `cd ~/work/uic_tct && git checkout -- notebooks && git pull`, then
   `python -m pip install -e '.[lab,notebook,dev]'` (adds ipywidgets). Restart Jupyter kernels.
2. Practise with `USE_FAKE = True`: connect, set 50 V, arm, ON, see the ramp, ALL OFF.
3. Close every other program that uses the supply (tct panel, GECO). `fuser -v /dev/ttyACM0` shows nothing.
4. Real supply, read only: `USE_FAKE = False`, **Connect**, do not press anything else. Check that
   * the board line shows DT5519E, serial 58753 and firmware 1.14 (tct values);
   * channel 0 shows the voltage and current you expect (e.g. ON, 185 V, about 0.93 uA);
   * polarity is negative on all channels (write down what the supply shows); interlock and board alarm as expected.
5. **Disconnect**, then run `00_hardware_check.ipynb`: it must read the HV (the port is free again).
6. Connect the panel again and run `00_hardware_check.ipynb` once more: it must refuse with
   "cannot open the HV port". Disconnect the panel.
7. Write test, only on a channel with **no cable connected** (tell me which one is free): set VSET 10 V,
   ramp up 5 V/s, Apply, arm, ON, wait for green and VMON 10 V, OFF, wait for 0 V.
   Look at `output/hv_log/<date>.log`: every command answered `#CMD:OK`.
Report anything that differs; nothing in this list changes channel 0.
