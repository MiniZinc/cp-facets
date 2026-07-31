#!/usr/bin/env python3
"""Shared matplotlib style + palette for the facet-evaluation paper figures.

Palette is the validated dataviz reference (categorical slots 1..8); the easy/
hard split uses slots 1 (blue) and 2 (orange), which pass all CVD/contrast gates
as an adjacent pair. Run under the venv python: experiments/facet-eval/.venv.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import OUT  # noqa: E402

# --- validated categorical palette (light mode) ---
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100",
          "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
EASY, HARD = SERIES[0], SERIES[1]          # solve-hardness split
INK, INK2, MUTED = "#0b0b0b", "#52514e", "#898781"
GRID, BASE = "#e1e0d9", "#c3c2b7"

plt.rcParams.update({
    "figure.dpi": 120,
    "savefig.dpi": 200,
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 9.5,
    "axes.labelsize": 9,
    "axes.edgecolor": BASE,
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "xtick.color": INK2, "ytick.color": INK2,
    "xtick.labelsize": 8, "ytick.labelsize": 8,
    "axes.labelcolor": INK, "text.color": INK,
    "legend.fontsize": 8, "legend.frameon": False,
    "lines.linewidth": 2.0,
})


def despine(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


BAND_CUTS = ((0.1, "100 ms"), (1.0, "1 s"), (10.0, "10 s"))


def mark_bands(ax, cuts=BAND_CUTS, top=True):
    """Vertical interactivity-band reference lines on a time (x) axis."""
    for c, lbl in cuts:
        ax.axvline(c, color=MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
        ax.annotate(lbl, xy=(c, 1.0 if top else 0.0),
                    xycoords=("data", "axes fraction"),
                    xytext=(2, -2 if top else 2), textcoords="offset points",
                    va="top" if top else "bottom", ha="left",
                    fontsize=7, color=MUTED)


def ecdf(xs):
    xs = sorted(xs)
    n = len(xs)
    ys = [(i + 1) / n for i in range(n)]
    return xs, ys


def save(fig, stem):
    fig.tight_layout()
    pdf, png = OUT / f"{stem}.pdf", OUT / f"{stem}.png"
    fig.savefig(pdf)
    fig.savefig(png)
    plt.close(fig)
    return pdf, png
