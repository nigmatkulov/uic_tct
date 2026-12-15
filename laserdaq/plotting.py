"""Common look of all plots: CMS style from mplhep, every panel 6 x 6 inches.

Use in a notebook:
    import matplotlib.pyplot as plt
    from laserdaq import plotting
    plotting.use_style()                                   # once, after importing matplotlib
    fig, ax = plt.subplots(1, 2, figsize=plotting.size(1, 2))   # 1 row x 2 panels = 12 x 6 in
    ...
    plotting.show()                                        # label every panel, tight layout, show

The label above each panel reads "ePIC Laser TCT" (only the style is CMS).
A panel title, if set, is moved to the right-hand side of that label line.
mplhep: https://mplhep.readthedocs.io (install: pip install mplhep, part of the [notebook] extra).
"""

import matplotlib.pyplot as plt

PANEL_IN = 6.0          # size of one panel in inches (Grigory, 2026-12-14)
LABEL = ("ePIC", "Laser TCT")


def use_style():
    """Switch matplotlib to the CMS style; a single plot is then 6 x 6 inches."""
    import mplhep as mh
    plt.style.use(mh.style.CMS)
    plt.rcParams["figure.figsize"] = (PANEL_IN, PANEL_IN)


def size(nrows=1, ncols=1):
    """figsize for a grid of 6 x 6 inch panels."""
    return (PANEL_IN * ncols, PANEL_IN * nrows)


def label(ax, right=None):
    """Write "ePIC Laser TCT" above the panel, and `right` (e.g. a title) on the right."""
    import mplhep as mh
    mh.label.exp_label(exp=LABEL[0], text=LABEL[1], data=True, com=None, rlabel=right or "",
                       loc=0, fontsize=16, ax=ax)


def show(fig=None, save=None):
    """Label every panel of the figure (colour bars skipped), tight layout, show.

    save: optional file name (e.g. "out/plot.png" or ".pdf"); the labelled figure is also written there.
    """
    fig = fig or plt.gcf()
    for ax in fig.axes:
        if ax.get_label() == "<colorbar>" or not ax.get_visible() or not ax.axison:
            continue
        title = ax.get_title()
        ax.set_title("")
        label(ax, title)
    fig.tight_layout()
    if save:
        fig.savefig(save, dpi=150)
    plt.show()


def amplitude_maps(x, y, amp, channels):
    """2 x 2 maps of the amplitude versus (x, y): one panel per strip channel and their average.

    x, y     : requested stage positions of the scan points (mm), one per point
    amp      : [point, channel] amplitude per point (mV), e.g. the mean of its waveforms
    channels : the scope channel of each column of ``amp`` (3 strips, e.g. [2, 3, 4])
    Points are put on the grid of the unique x and y values; missing points stay empty.
    All four panels share one colour range (min to max of all strips), so colours compare directly.
    """
    import numpy as np
    xs, ys = np.unique(np.round(x, 4)), np.unique(np.round(y, 4))
    ix, iy = np.searchsorted(xs, np.round(x, 4)), np.searchsorted(ys, np.round(y, 4))

    def grid(values):
        g = np.full((len(ys), len(xs)), np.nan)
        g[iy, ix] = values
        return g

    panels = [(f"ch{c}", amp[:, k]) for k, c in enumerate(channels)]
    panels.append((f"mean ch{channels[0]}-{channels[-1]}", np.nanmean(amp, axis=1)))
    vmin, vmax = np.nanmin(amp), np.nanmax(amp)      # one colour range for all four panels
    fig, axes = plt.subplots(2, 2, figsize=size(2, 2))
    for ax, (name, values) in zip(axes.flat, panels):
        m = ax.pcolormesh(xs, ys, grid(values), shading="nearest", vmin=vmin, vmax=vmax)
        fig.colorbar(m, ax=ax, label="mean amplitude [mV]")
        ax.set(xlabel="x [mm]", ylabel="y [mm]", title=name)
    for ax in axes.flat[len(panels):]:
        ax.axis("off")
    show(fig)
