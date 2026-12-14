"""laserdaq: small, student-friendly laser (TCT) data taking for AC-LGAD sensors.

Modules
-------
config    read the lab and run TOML files
scope     Agilent MSO7104B oscilloscope over pyvisa
stages    three Zaber X-LSM200A stages (X, Y, Z) with safety checks
hv        CAEN DT5519EN high-voltage monitor (and guarded voltage change)
storage   one HDF5 file per run: write point by point, read back with read_run()
scan      the point loop that ties everything together
features  pulse features (baseline, amplitude, CFD time, ...) shared by every analysis
fake      fake instruments for tests and practice without hardware
"""

__version__ = "0.1.0"
