"""Common look of all plots: CMS style from mplhep, every panel 6 x 6 inches.

Use in a notebook:
    import matplotlib.pyplot as plt
    from laserdaq import plotting
    plotting.use_style()                                   # once, after importing matplotlib
    fig, ax = plt.subplots(1, 2, figsize=plotting.size(1, 2))   # 1 row x 2 panels = 12 x 6 in
    ...
    plotting.show()                                        # label every panel, tight layout, show

The label above each panel reads "UIC Laser TCT" (not "CMS": these are not CMS results).
A panel title, if set, is moved to the right-hand side of that label line.
mplhep: https://mplhep.readthedocs.io (install: pip install mplhep, part of the [notebook] extra).
"""

import matplotlib.pyplot as plt

PANEL_IN = 6.0          # size of one panel in inches (Grigory, 2026-12-14)
LABEL = ("UIC", "Laser TCT")


def use_style():
    """Switch matplotlib to the CMS style; a single plot is then 6 x 6 inches."""
    import mplhep as mh
    plt.style.use(mh.style.CMS)
    plt.rcParams["figure.figsize"] = (PANEL_IN, PANEL_IN)


def size(nrows=1, ncols=1):
    """figsize for a grid of 6 x 6 inch panels."""
    return (PANEL_IN * ncols, PANEL_IN * nrows)


def label(ax, right=None):
    """Write 'UIC Laser TCT' above the panel, and `right` (e.g. a title) on the right."""
    import mplhep as mh
    mh.label.exp_label(exp=LABEL[0], text=LABEL[1], data=True, com=None, rlabel=right or "",
                       loc=0, fontsize=16, ax=ax)


def show(fig=None):
    """Label every panel of the figure (colour bars skipped), tight layout, show."""
    fig = fig or plt.gcf()
    for ax in fig.axes:
        if ax.get_label() == "<colorbar>" or not ax.get_visible() or not ax.axison:
            continue
        title = ax.get_title()
        ax.set_title("")
        label(ax, title)
    fig.tight_layout()
    plt.show()
