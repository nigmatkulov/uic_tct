"""Read the two configuration files.

* ``configs/lab.toml``  : things that belong to the laboratory (ports, serial numbers,
  safety limits). Changes rarely and only after a check of the setup.
* ``configs/runs/*.toml``: one file per measurement (scan points, expected scope settings,
  laser settings, sensor name ...).

Both are plain TOML files, read into ordinary Python dictionaries so that students can
print and inspect them. The raw text is also stored inside every data file.
"""

import hashlib
import tomllib
from pathlib import Path


def load(path):
    """Return (dict, text, sha256) of one TOML file."""
    text = Path(path).read_text()
    return tomllib.loads(text), text, hashlib.sha256(text.encode()).hexdigest()


def require(cfg, *keys):
    """Return cfg[k1][k2]..., with a clear error if a key is missing.

    Example: require(lab, "stages", "port")
    """
    value = cfg
    for i, key in enumerate(keys):
        if not isinstance(value, dict) or key not in value:
            raise KeyError("missing config entry: " + ".".join(keys[: i + 1]))
        value = value[key]
    return value
