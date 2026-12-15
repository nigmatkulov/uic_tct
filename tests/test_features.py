"""Timing options of features.pulse_features on pulses with a KNOWN arrival time."""

import numpy as np

from laserdaq import features


def _pulses(n=400, dt=0.5, rise_ns=0.8, seed=1):
    """Negative pulses (Gaussian-shaped edge, ~1 ns) at a known time, sampled at random phase."""
    rng = np.random.default_rng(seed)
    t = np.arange(200) * dt - 10.0
    t0 = 50.0 + rng.uniform(0, dt, n)                       # true time: anywhere between samples
    shape = lambda x: np.where(x < 0, np.exp(-0.5 * (x / rise_ns) ** 2), np.exp(-x / 2.0))
    v = -0.020 * shape(t[None, :] - t0[:, None])            # 20 mV, in V
    return v, t, t0


def _spread(v, t, t0, **kw):
    f = features.pulse_features(v, t, (-8, 40), (45, 60), **kw)
    d = f["t_cfd_ns"] - t0
    return np.std(d - np.mean(d))


def test_upsampling_removes_the_sampling_phase_error():
    v, t, t0 = _pulses()
    plain = _spread(v, t, t0)                                      # no noise: only the method's error
    better = _spread(v, t, t0, cfd_level="amp_fit", upsample=10)
    assert better < 0.5 * plain


def test_fixed_level_ignores_the_overshoot():
    """Sync-like step (1 ns ramp) whose overshoot changes from shot to shot: a fixed threshold
    gives the true time, a 50 % fraction of the (overshooting) maximum does not."""
    t = np.arange(200) * 0.5 - 10.0
    rng = np.random.default_rng(2)
    n = 200
    t0 = rng.uniform(0, 0.5, n)                                  # time of the 1.2 V crossing
    over = rng.uniform(0.0, 0.5, n)                              # overshoot 0 - 50 %
    x = t[None, :] - t0[:, None]
    ramp = 2.4 * np.clip(x / 1.0 + 0.5, 0, 1)                    # 0 -> 2.4 V in 1 ns
    v = ramp + (2.4 * over)[:, None] * np.exp(-0.5 * ((x - 1.8) / 0.3) ** 2)   # bump after the edge
    fixed = features.pulse_features(v, t, (-9, -2), (-2, 10), polarity=+1, fixed_level_mv=1200.0)
    frac = features.pulse_features(v, t, (-9, -2), (-2, 10), polarity=+1, cfd=0.5)
    assert np.max(np.abs(fixed["t_cfd_ns"] - t0)) < 0.02
    assert np.std(frac["t_cfd_ns"] - t0) > 2 * np.std(fixed["t_cfd_ns"] - t0)
