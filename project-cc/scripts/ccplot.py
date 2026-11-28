"""
Shared plot styling, so every experiment's figures look the same.

Each algorithm keeps one fixed color everywhere (validated categorical slots
1-3), plus a hatch so bars never differ by color alone.
"""

import matplotlib

matplotlib.use("Agg")  # write files only; no display needed

ALGO_STYLE = {
    "reno": dict(color="#2a78d6", hatch="", label="Reno", stacked_color="#161678"),
    "cubic": dict(color="#eb6834", hatch="//", label="CUBIC", stacked_color="#880f06"),
    "bbr": dict(color="#1baf7a", hatch="..", label="BBR", stacked_color="#076121"),
}

# Text and axis tokens: text never wears a series color.
INK, MUTED, GRID = "#2b2b29", "#6b6a63", "#e4e3dd"


def style_axes(ax) -> None:
    """Recessive axes: light horizontal grid, no top/right spines."""
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelcolor=INK)
