"""One visual language for every simulator-driven figure (README, site, notebooks).

Every script in ``docs/figures/sim/`` draws through this module. The palette, chrome,
fonts and ramps come from ``docs/figures/tokens.py`` — the single source the site CSS,
the scripted SVGs and ``highuvlith.viz`` share — so a chart reads the same wherever it
appears: a fixed categorical order, one-hue sequential ramps, a blue <-> red diverging
pair, thin marks and recessive chrome.

Surfaces
    Figures are drawn on a transparent background and validated against the two
    page surfaces they sit on: the site's light page ``#ffffff`` and its dark
    ("slate") page ``#201e29`` (Material's ``hsl(250 15% 14%)`` with the site's
    violet hue 250). They also read on GitHub's ``#ffffff`` / ``#0d1117``.

Categorical palette (identity; assign slots in order, never cycle)
    ``tokens.SERIES`` — light ``#2a78d6 #eb6834 #1baf7a #eda100 #e87ba4 #008300 #4a3aa7 #e34948``,
    dark ``#4690ea #e5642e #1fab78 #c98f00 #df5f8d #2e952e #9a8ff0 #ec6f6f`` (lifted in the
    dark-mode pass: every dark slot 4.26-5.91:1 on ``#201e29``, was 3.32-5.35). Adjacent pairs
    pass in both modes (worst CVD Delta E, OKLab x100, Machado 2009 protan/deutan: 9.1 light /
    8.9 dark; normal vision 19.6 / 18.7); the first three slots also pass all-pairs (scatter).
    Light-mode aqua, yellow and magenta sit below 3:1 on white, so charts that use them carry
    direct labels (and captions/tables carry the numbers). The numbers are in the figures README.

Field ramp (2D images of intensity, dose, height; mode-invariant)
    One blue hue, OKLab-interpolated through ``tokens.FIELD_ANCHORS_OKLCH`` (the documented
    blue ramp steps 100-700, extended at both ends to near-black and near-white). Dark means
    "no light / no dose", light means "full" in BOTH themes: these images depict light, so
    brightness carries the quantity. Every such image has a colour bar.

Diverging pair
    ``tokens.DIVERGING``: blue <-> red with a neutral grey midpoint (light ``#f0efec``, dark ``#3b3943``).

Chrome
    ``tokens.THEMES``: light ink ``#0b0b0b``, secondary ``#52514e`` (7.9:1), muted ``#6b6a65``
    (5.4:1), grid ``#e1e0d9``, axis ``#c3c2b7``; dark ink ``#f4f3f8``, secondary ``#c6c4ce``
    (9.5:1), muted ``#9b99a3`` (5.9:1), grid ``#3a3846`` (1.43:1), axis ``#625f6b`` (2.63:1).
    Text never wears a series colour; identity comes from the mark beside it.

Type and marks
    ``tokens.FONT_MPL`` (Helvetica Neue / Helvetica / Arial / Liberation Sans / DejaVu Sans,
    first available). Base 9.5 pt at 100 dpi logical, rendered at 2x. Lines 2 px, markers
    >= 8 px with a 2 px surface ring, hairline solid grid, dashed lines only for limits,
    thresholds and projections.

Outputs (``save_figure`` / ``render_variants``)
    A matplotlib figure -> 2x PNG (losslessly optimized, metadata in the ``Source`` chunk)
    or SVG; an SVG *string* (svgkit) -> written verbatim, with the designed still derived
    for a two-layer animation; a *list of figures* -> an APNG (``-anim-<theme>.png``, one shared
    8-bit palette, opaque on the theme surface), the resting frame as ``-still-<theme>.png`` at 2x
    and, with ``extra={"gif": True}``, a README GIF (<= 128 colours, no dithering, opaque on
    github.com's surface ``README_SURFACE``). Loop policy: APNG and GIF play ``ANIM_PLAYS`` (3)
    times and every play ends on the designed still held ``REST_HOLD_MS``. Pillow is
    imported lazily inside the writers, so ``--check`` and ``--verify`` never need it.

Width class
    A figure shown in the docs text column (688-690 px at a 1440 px window) is authored at
    ``page_figsize(row_height, panels)``: at most ``PAGE_WIDTH`` = 7.2 in, at most
    ``MAX_PANELS_PER_ROW`` panels per row (``panel_grid`` lays out 3 + 2 for five panels).
    Binary pupils are drawn with ``pupil_disk`` (the svgkit D5 look).
"""

from __future__ import annotations

import io
import math
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.transforms  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_rgb  # noqa: E402

_HERE = Path(__file__).resolve().parent
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))
import tokens  # noqa: E402

# ---------------------------------------------------------------------------
# Tokens (read from docs/figures/tokens.py)
# ---------------------------------------------------------------------------

FONT_STACK = list(tokens.FONT_MPL)


def font_families() -> list[str]:
    """The installed members of ``FONT_STACK``, in order, ending with DejaVu Sans.

    Used as an explicit ``font.family`` list so matplotlib falls back glyph by
    glyph (e.g. arrows and subscript digits missing from Helvetica Neue).
    """
    from matplotlib import font_manager

    installed = {f.name for f in font_manager.fontManager.ttflist}
    fams = [f for f in FONT_STACK if f in installed]
    return fams if "DejaVu Sans" in fams else fams + ["DejaVu Sans"]

#: Logical resolution (px per inch) at which sizes are specified; PNGs are
#: written at 2x this for sharp rendering on high-density screens.
LOGICAL_DPI = 100
EXPORT_SCALE = 2

#: Figure widths in inches at ``LOGICAL_DPI``. These are the historical widths (800 / 960 px
#: logical); a page figure is shown in the ~688 px text column, so at these widths its labels
#: shrink by 0.86 / 0.72. New and re-authored page figures use :func:`page_figsize`.
FULL_WIDTH = 8.0
WIDE_WIDTH = 9.6

#: The width class of a page figure (dark-mode audit F3, visuals audit 5(4)). The Material text
#: column is 688–690 px wide at a 1440 px window, and a 2× PNG or a wide SVG is scaled down to
#: it, so a figure authored at ``PAGE_WIDTH`` in (720 px logical) keeps 9.5 / 8.5 pt labels at
#: about 12.6 / 11.3 px on screen. ``COLUMN_PX`` is the width ``check_figures.py --check``
#: measures label sizes at.
PAGE_WIDTH = 7.2
COLUMN_PX = 688
#: At most this many panels side by side in one row of a page figure; more go to a second row.
MAX_PANELS_PER_ROW = 3

#: Animation frames render at 1x and 800 px wide (DESIGN §5.0); at most this many frames.
MAX_FRAMES = 48
ANIM_WIDTH_PX = 800

#: Loop policy for raster animations (visuals audit 4(1)): play ``ANIM_PLAYS`` times, then rest on
#: the designed still. The writers append the still frame with a ``REST_HOLD_MS`` hold, so every
#: play ends on it and playback stops there. The two formats count differently: an APNG's acTL
#: ``num_plays`` is the number of plays (Pillow ``loop=3`` = three plays); a GIF's NETSCAPE2.0
#: count is the number of *repeats* after the first play (Pillow ``loop=2`` = three plays in
#: Chromium, Firefox and WebKit). ``loop=0`` would mean forever in both.
ANIM_PLAYS = 3
APNG_LOOP = ANIM_PLAYS
GIF_LOOP = ANIM_PLAYS - 1
REST_HOLD_MS = 2000

#: The page surface a README GIF is flattened onto, per theme: github.com's own (``#ffffff`` /
#: ``#0d1117``), not the site's ``#201e29`` (visuals audit 4(3)). A GIF has no alpha worth the
#: name, so it is opaque on the surface it is made for.
README_SURFACE = {"light": "#ffffff", "dark": "#0d1117"}


@dataclass(frozen=True)
class Theme:
    """Colour tokens for one page surface."""

    name: str
    surface: str
    ink: str
    ink2: str
    muted: str
    grid: str
    axis: str
    series: tuple[str, ...]
    diverging_mid: str
    band: str  # faint fill for tolerance bands / windows (mark-free areas)

    def s(self, slot: int) -> str:
        """Categorical colour for 1-based ``slot`` (fixed order, never cycled)."""
        if not 1 <= slot <= len(self.series):
            raise ValueError(f"categorical slot {slot} outside 1..{len(self.series)}")
        return self.series[slot - 1]

    @property
    def grades(self) -> dict[str, str]:
        """Grade colours of this theme (slug -> hex), for chips drawn with ``tokens.chip``."""
        return tokens.theme(self.name)["grades"]


def _theme(name: str) -> Theme:
    t = tokens.THEMES[name]
    return Theme(name=name, surface=t["surface"], ink=t["ink"], ink2=t["ink2"], muted=t["muted"], grid=t["grid"],
                 axis=t["axis"], series=tuple(tokens.SERIES[name]), diverging_mid=tokens.DIVERGING[name][1], band=t["band"])


LIGHT = _theme("light")
DARK = _theme("dark")
THEMES = (LIGHT, DARK)

#: Ordinal ramps (ordered classes such as doses): one hue, monotone lightness,
#: validated with the palette checker's --ordinal mode on each surface. Light
#: mode runs light -> dark (more = darker); dark mode runs dark -> light.
ORDINAL = tokens.ORDINAL


def ordinal(theme: "Theme", n: int) -> list[str]:
    """``n`` (<= 5) evenly spaced steps of the theme's ordinal ramp, low -> high."""
    ramp = ORDINAL[theme.name]
    if not 1 <= n <= len(ramp):
        raise ValueError(f"ordinal ramp has {len(ramp)} validated steps, asked for {n}")
    if n == 1:
        return [ramp[2]]
    return [ramp[round(i * (len(ramp) - 1) / (n - 1))] for i in range(n)]

#: Documented blue ramp (steps 100..700), light -> dark.
BLUE_RAMP = tokens.FIELD_RAMP

# Field-ramp anchors (OKLCH L, C, h), dark -> light.
_FIELD_ANCHORS_OKLCH = tokens.FIELD_ANCHORS_OKLCH


# ---------------------------------------------------------------------------
# Colour maths (OKLab <-> sRGB) for the ramps
# ---------------------------------------------------------------------------


def _lin_to_srgb(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklab_to_rgb(lab: tuple[float, float, float]) -> tuple[float, float, float]:
    """OKLab -> gamma-encoded sRGB in [0, 1] (clipped)."""
    L, a, b = lab
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    bb = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return (_lin_to_srgb(r), _lin_to_srgb(g), _lin_to_srgb(bb))


def rgb_to_oklab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Gamma-encoded sRGB in [0, 1] -> OKLab."""
    r, g, b = (_srgb_to_lin(c) for c in rgb)
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _oklch_to_oklab(lch: tuple[float, float, float]) -> tuple[float, float, float]:
    L, C, h = lch
    return (L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))


def _ramp_from_oklab(anchors: Sequence[tuple[float, float, float]], name: str, n: int = 256) -> LinearSegmentedColormap:
    """Colormap interpolated linearly in OKLab through ``anchors`` (evenly spaced)."""
    k = len(anchors) - 1
    colours = []
    for i in range(n):
        t = i / (n - 1) * k
        j = min(int(t), k - 1)
        f = t - j
        lab = tuple(anchors[j][c] * (1 - f) + anchors[j + 1][c] * f for c in range(3))
        colours.append(oklab_to_rgb(lab))  # type: ignore[arg-type]
    return LinearSegmentedColormap.from_list(name, colours, N=n)


def field_cmap() -> LinearSegmentedColormap:
    """Mode-invariant single-hue ramp for 2D fields: dark = 0, light = maximum."""
    return _ramp_from_oklab([_oklch_to_oklab(a) for a in _FIELD_ANCHORS_OKLCH], "huv_field")


def diverging_cmap(theme: Theme) -> LinearSegmentedColormap:
    """blue <-> neutral <-> red, interpolated in OKLab (equal arms)."""
    blue = rgb_to_oklab(to_rgb(theme.s(1)))
    red = rgb_to_oklab(to_rgb(theme.s(8)))
    mid = rgb_to_oklab(to_rgb(theme.diverging_mid))
    return _ramp_from_oklab([blue, mid, red], f"huv_div_{theme.name}")


def mix(a: str, b: str, t: float) -> str:
    """sRGB mix of two hex colours (t = 0 -> a, 1 -> b)."""
    ra, rb = to_rgb(a), to_rgb(b)
    return "#%02x%02x%02x" % tuple(round(255 * (x * (1 - t) + y * t)) for x, y in zip(ra, rb))


def sci(value: float, digits: int = 2) -> str:
    """Readable number for labels: plain for 0.01..1e4, mathtext ``a×10^b`` otherwise."""
    if value == 0 or not math.isfinite(value):
        return f"{value:g}"
    if 1e-2 <= abs(value) < 1e4:
        return f"{float(f'{value:.3g}'):g}"
    exp = int(math.floor(math.log10(abs(value))))
    mant = value / 10 ** exp
    if round(mant, digits - 1) >= 10:
        mant /= 10
        exp += 1
    return rf"${mant:.{digits - 1}f}\times10^{{{exp}}}$"


def text_on(fill_rgb: Sequence[float], theme: Theme) -> str:
    """Ink for text set inside a coloured fill: white or near-black by luminance."""
    lum = 0.2126 * _srgb_to_lin(fill_rgb[0]) + 0.7152 * _srgb_to_lin(fill_rgb[1]) + 0.0722 * _srgb_to_lin(fill_rgb[2])
    return "#0b0b0b" if lum > 0.25 else "#ffffff"


def chip(ax, grade: str, xy, theme: Theme, **kw):
    """A grade / rung chip on ``ax`` with the shared CHIP geometry (see ``tokens.chip``)."""
    return tokens.chip(ax, grade, xy, theme.name, **kw)


def provenance_style(kind: str, color: str, theme: Theme) -> dict:
    """matplotlib marker/patch kwargs for one ``tokens.PROVENANCE`` class (measured, calibrated, reported,
    assumed, announced, projection/roadmap). Charts that use it carry the legend."""
    p = tokens.PROVENANCE[kind]
    kw: dict = {}
    if p.get("hatch"):
        kw.update(facecolor="none", edgecolor=color, hatch=p["hatch"], linewidth=HAIR_PT)
    elif p.get("fill", False):
        kw.update(facecolor=color, edgecolor=theme.surface if not p.get("ring") else color, linewidth=RING_PT if not p.get("ring") else 2.4 * 72 / LOGICAL_DPI)
        if p.get("alpha"):
            kw["alpha"] = p["alpha"]
    else:
        kw.update(facecolor="none", edgecolor=color, linewidth=1.6 * 72 / LOGICAL_DPI)
        if p.get("dash"):
            kw["linestyle"] = (0, p["dash"])
    return kw


# ---------------------------------------------------------------------------
# matplotlib setup
# ---------------------------------------------------------------------------

BASE_PT = tokens.TYPE["mpl_base_pt"]
SMALL_PT = tokens.TYPE["mpl_small_pt"]
TITLE_PT = 10.5
LINE_PT = 2.0 * 72 / LOGICAL_DPI  # 2 px
HAIR_PT = 1.0 * 72 / LOGICAL_DPI  # 1 px
MARKER_PT = 8.4 * 72 / LOGICAL_DPI  # >= 8 px diameter
RING_PT = 2.0 * 72 / LOGICAL_DPI  # 2 px surface ring


def rc(theme: Theme) -> dict[str, object]:
    """rcParams for ``theme`` (transparent background, recessive chrome)."""
    return {
        "font.family": font_families(),
        "font.sans-serif": FONT_STACK,
        "font.size": BASE_PT,
        "axes.titlesize": TITLE_PT,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.titlepad": 8.0,
        "axes.titlecolor": theme.ink,
        "axes.labelsize": BASE_PT,
        "axes.labelcolor": theme.ink2,
        "axes.edgecolor": theme.axis,
        "axes.linewidth": HAIR_PT,
        "axes.facecolor": "none",
        "axes.grid": False,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.prop_cycle": matplotlib.cycler(color=list(theme.series)),
        "grid.color": theme.grid,
        "grid.linewidth": HAIR_PT,
        "grid.linestyle": "-",
        "xtick.color": theme.axis,
        "ytick.color": theme.axis,
        "xtick.labelcolor": theme.ink2,
        "ytick.labelcolor": theme.ink2,
        "xtick.labelsize": SMALL_PT,
        "ytick.labelsize": SMALL_PT,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.major.width": HAIR_PT,
        "ytick.major.width": HAIR_PT,
        "xtick.minor.size": 1.8,
        "ytick.minor.size": 1.8,
        "xtick.minor.width": HAIR_PT,
        "ytick.minor.width": HAIR_PT,
        "lines.linewidth": LINE_PT,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "lines.markersize": MARKER_PT,
        "lines.markeredgewidth": RING_PT,
        "legend.frameon": False,
        "legend.fontsize": SMALL_PT,
        "legend.labelcolor": theme.ink2,
        "legend.handlelength": 1.6,
        "legend.borderaxespad": 0.2,
        "figure.facecolor": "none",
        "figure.edgecolor": "none",
        "figure.dpi": LOGICAL_DPI,
        "savefig.facecolor": "none",
        "savefig.edgecolor": "none",
        "savefig.transparent": True,
        "image.interpolation": "nearest",
        "mathtext.default": "regular",
        "text.color": theme.ink,
        "svg.fonttype": "path",
        "svg.hashsalt": "highuvlith-sim",
    }


@contextmanager
def use(theme: Theme) -> Iterator[Theme]:
    """Context manager applying ``theme``'s rcParams."""
    with matplotlib.rc_context(rc(theme)):
        yield theme


def style_axes(ax, theme: Theme, grid: str | None = "y") -> None:
    """Recessive axes: hairline solid grid behind the data, no top/right spines."""
    if grid:
        ax.grid(True, axis=grid, color=theme.grid, linewidth=HAIR_PT, linestyle="-")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(theme.axis)


def image_axes(ax, theme: Theme) -> None:
    """Axes that frame a 2D field: thin axis-coloured frame, ticks outside."""
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(True)
        ax.spines[side].set_color(theme.axis)
        ax.spines[side].set_linewidth(HAIR_PT)


def panel_rows(panels: int) -> int:
    """Rows a page figure of ``panels`` side-by-side panels needs (at most ``MAX_PANELS_PER_ROW`` per row)."""
    if panels < 1:
        raise ValueError(f"panels must be >= 1, got {panels}")
    return math.ceil(panels / MAX_PANELS_PER_ROW)


def page_figsize(height_in: float, panels: int = 1, *, width_in: float = PAGE_WIDTH) -> tuple[float, float]:
    """``figsize`` for a figure shown in the docs text column: width <= ``PAGE_WIDTH`` (7.2 in).

    ``height_in`` is the height of **one row** of panels. With ``panels`` above
    ``MAX_PANELS_PER_ROW`` the figure gets ``panel_rows(panels)`` rows and the height grows to
    match (lay them out with :func:`panel_grid`). ``width_in`` may be narrower, never wider:
    a wider figure is scaled down into the 688 px column and its labels shrink with it.
    """
    if height_in <= 0:
        raise ValueError(f"height_in must be positive, got {height_in}")
    return (min(width_in, PAGE_WIDTH), height_in * panel_rows(panels))


def panel_grid(fig, panels: int, *, wspace: float = 0.35, hspace: float = 0.45, **subplot_kw) -> list:
    """``panels`` axes on ``fig`` in rows of at most ``MAX_PANELS_PER_ROW``; a short last row is centred.

    The page-figure answer to a five-panel strip: 3 + 2 (or 2 + 2, 3 + 3 …) instead of five
    slivers that the 688 px column would shrink to unreadable labels. Returns the axes in
    reading order. Pair it with ``plt.figure(figsize=page_figsize(row_height, panels))``.
    """
    from matplotlib.gridspec import GridSpec  # noqa: PLC0415

    rows = panel_rows(panels)
    cols = min(panels, MAX_PANELS_PER_ROW) if rows == 1 else math.ceil(panels / rows)
    gs = GridSpec(rows, 2 * cols, figure=fig, wspace=wspace, hspace=hspace)
    axes = []
    left = panels
    for r in range(rows):
        n = min(cols, left)
        off = cols - n  # half-cells: centre a short row
        for c in range(n):
            axes.append(fig.add_subplot(gs[r, off + 2 * c: off + 2 * c + 2], **subplot_kw))
        left -= n
    return axes


def pupil_disk(ax, theme: Theme, *, fill=None, extent: float = 1.0, sigma: float | None = None,
               sigma_inner: float | None = None, poles: Sequence[tuple[float, float, float]] | None = None,
               coherent: float | None = None, support: float | None = None, rim: bool = True, threshold: float = 0.0,
               zorder: float = 2.0) -> dict:
    """A binary pupil on ``ax`` in the D5 look of ``svgkit.pupil`` (one pupil vocabulary, visuals audit 3).

    The source region is a flat ``tokens.theme(theme)["pupil"]["fill"]`` with a
    ``pupil_stroke`` outline, the pupil rim (radius 1 = NA) is a ``ink2`` circle and the
    optional ``support`` circle (radius in pupil units, normally 1 + σ) is dashed in the pupil
    ``support`` colour. The region is either

    * ``fill``: a sampled 2-D array (an engine ``pupil_fill``, rows = y, first row = bottom,
      covering ``[-extent, extent]²``) drawn where it exceeds ``threshold``, outlined by its
      contour; or
    * a drawn shape: ``sigma`` (a conventional disc), ``sigma`` + ``sigma_inner`` (annular),
      ``poles`` = ``[(sx, sy, radius), …]`` in pupil units.

    ``coherent`` adds the near-coherent core tint (radius in pupil units). The axes get an
    equal aspect; limits and ticks are the caller's. Returns the theme's pupil palette.
    """
    import numpy as np  # noqa: PLC0415
    from matplotlib.colors import ListedColormap  # noqa: PLC0415
    from matplotlib.patches import Circle, Wedge  # noqa: PLC0415

    t = tokens.theme(theme.name)
    pal, stroke = t["pupil"], t["pupil_stroke"]
    edge = dict(edgecolor=stroke["fill"], linewidth=HAIR_PT, zorder=zorder)
    if fill is not None:
        a = np.asarray(fill, dtype=float)
        on = a > threshold
        ax.imshow(np.ma.masked_where(~on, np.ones_like(a)), origin="lower", extent=[-extent, extent, -extent, extent],
                  cmap=ListedColormap([pal["fill"]]), vmin=0, vmax=1, interpolation="nearest", zorder=zorder)
        if on.any() and not on.all():
            ny, nx = a.shape
            xs = np.linspace(-extent, extent, nx)
            ys = np.linspace(-extent, extent, ny)
            ax.contour(xs, ys, on.astype(float), levels=[0.5], colors=[stroke["fill"]], linewidths=HAIR_PT,
                       zorder=zorder + 0.05)
    elif poles:
        for sx, sy, pr in poles:
            ax.add_patch(Circle((sx, sy), pr, facecolor=pal["fill"], **edge))
    elif sigma is not None and sigma_inner is not None:
        ax.add_patch(Wedge((0, 0), sigma, 0, 360, width=sigma - sigma_inner, facecolor=pal["fill"], **edge))
    elif sigma is not None:
        ax.add_patch(Circle((0, 0), sigma, facecolor=pal["fill"], **edge))
    if coherent:
        ax.add_patch(Circle((0, 0), coherent, facecolor=pal["coherent_core"], edgecolor=stroke["coherent_core"],
                            linewidth=HAIR_PT, zorder=zorder + 0.1))
    if support:
        ax.add_patch(Circle((0, 0), support, facecolor="none", edgecolor=pal["support"], linestyle=(0, (4, 3)),
                            linewidth=HAIR_PT * 1.2, zorder=zorder + 0.2))
    if rim:
        ax.add_patch(Circle((0, 0), 1.0, facecolor="none", edgecolor=theme.ink2, linewidth=1.6 * 72 / LOGICAL_DPI,
                            zorder=zorder + 0.3))
    ax.set_aspect("equal")
    return pal


def colorbar(fig, mappable, ax, theme: Theme, label: str, **kw):
    """Slim colour bar with theme chrome."""
    cb = fig.colorbar(mappable, ax=ax, fraction=kw.pop("fraction", 0.046), pad=kw.pop("pad", 0.03), **kw)
    cb.outline.set_edgecolor(theme.axis)
    cb.outline.set_linewidth(HAIR_PT)
    cb.ax.tick_params(colors=theme.axis, labelcolor=theme.ink2, labelsize=SMALL_PT, width=HAIR_PT, length=2.5)
    cb.set_label(label, color=theme.ink2, fontsize=SMALL_PT)
    return cb


def _offset(ax, dx_px: float = 0.0, dy_px: float = 0.0, base=None):
    """``base`` transform shifted by a fixed screen offset in logical pixels."""
    from matplotlib.transforms import offset_copy

    return offset_copy(base if base is not None else ax.transData, fig=ax.figure,
                       x=dx_px * 72 / LOGICAL_DPI, y=dy_px * 72 / LOGICAL_DPI, units="points")


def limit_line(ax, value: float, theme: Theme, label: str | None = None, axis: str = "x", where: float = 0.97,
               side: str = "left", va: str = "top", gap_px: float = 3.0, **kw):
    """Dashed reference line (a limit / threshold / projection) with a muted label beside it.

    For a vertical line (``axis="x"``) the label is rotated and placed on ``side``
    of the line, starting at ``where`` (axes fraction) and running towards
    ``va``; for a horizontal line it sits above (``va="bottom"``) or below.
    """
    line_kw = dict(color=theme.ink2, linewidth=HAIR_PT * 1.3, linestyle=(0, (4, 3)), zorder=1.5)
    line_kw.update(kw)
    if axis == "x":
        ax.axvline(value, **line_kw)
        if label:
            dx = -gap_px if side == "left" else gap_px
            ax.text(value, where, label, transform=_offset(ax, dx, 0, ax.get_xaxis_transform()),
                    ha="right" if side == "left" else "left", va=va, color=theme.ink2, fontsize=SMALL_PT,
                    rotation=90)
    else:
        ax.axhline(value, **line_kw)
        if label:
            dy = gap_px if va == "bottom" else -gap_px
            ax.text(where, value, label, transform=_offset(ax, 0, dy, ax.get_yaxis_transform()),
                    ha="right" if side == "left" else "left", va=va, color=theme.ink2, fontsize=SMALL_PT)


def end_label(ax, x: float, y: float, text: str, theme: Theme, dx_px: float = 6.0, dy_px: float = 0.0, **kw):
    """Direct label at a line end, in secondary ink (never the series colour)."""
    kw.setdefault("color", theme.ink2)
    kw.setdefault("fontsize", SMALL_PT)
    kw.setdefault("va", "center")
    kw.setdefault("ha", "left")
    return ax.annotate(text, (x, y), xytext=(dx_px * 72 / LOGICAL_DPI, dy_px * 72 / LOGICAL_DPI),
                       textcoords="offset points", annotation_clip=False, **kw)


def end_labels(ax, items, theme: Theme, min_gap_px: float = 14.0, dx_px: float = 8.0, **kw):
    """Direct labels for several line ends without collisions.

    ``items`` is a list of ``(x, y, text)`` in data coordinates. Labels keep their
    natural heights where possible; overlapping labels are spread apart (clusters
    are centred on the mean of their members' heights) and get a hairline leader
    back to their line end. Call after the axes limits and layout are final.
    """
    ax.figure.canvas.draw()
    scale = ax.figure.dpi / LOGICAL_DPI
    pts = [(x, y, t, ax.transData.transform((x, y))[1] / scale) for x, y, t in items]
    order = sorted(range(len(pts)), key=lambda i: pts[i][3])
    clusters = [[i] for i in order]  # each cluster: member indices (ascending desired y)

    def centre(cl):
        return sum(pts[i][3] for i in cl) / len(cl)

    def bounds(cl):
        c = centre(cl)
        span = (len(cl) - 1) * min_gap_px
        return c - span / 2, c + span / 2

    merged = True
    while merged:
        merged = False
        for k in range(len(clusters) - 1):
            lo_hi = bounds(clusters[k])[1]
            hi_lo = bounds(clusters[k + 1])[0]
            if hi_lo - lo_hi < min_gap_px:
                clusters[k] = clusters[k] + clusters[k + 1]
                del clusters[k + 1]
                merged = True
                break
    placed = {}
    for cl in clusters:
        lo, _ = bounds(cl)
        for j, i in enumerate(cl):
            placed[i] = lo + j * min_gap_px
    out = []
    for i, (x, y, text, ypx) in enumerate(pts):
        dy = placed[i] - ypx
        props = dict(color=theme.ink2, fontsize=SMALL_PT, va="center", ha="left")
        props.update(kw)
        arrow = None
        if abs(dy) > 2.5:
            arrow = dict(arrowstyle="-", color=theme.axis, lw=HAIR_PT, shrinkA=0, shrinkB=2)
        out.append(ax.annotate(text, (x, y), xytext=(dx_px * 72 / LOGICAL_DPI, dy * 72 / LOGICAL_DPI),
                               textcoords="offset points", annotation_clip=False, arrowprops=arrow, **props))
    return out


def dot(ax, x, y, color: str, theme: Theme, size_px: float = 8.4, zorder: float = 3, marker: str = "o", filled: bool = True, **kw):
    """Marker(s) with a 2 px surface ring so they stay legible over lines."""
    size_pt = size_px * 72 / LOGICAL_DPI
    kw.setdefault("clip_on", False)
    return ax.plot(x, y, linestyle="none", marker=marker, markersize=size_pt,
                   markerfacecolor=color if filled else theme.surface, markeredgecolor=theme.surface if filled else color,
                   markeredgewidth=RING_PT if filled else 1.6 * 72 / LOGICAL_DPI, zorder=zorder, **kw)


class RoundedBar(matplotlib.patches.Patch):
    """A thin bar from ``base`` to ``value`` with a 4 px rounded data end.

    Geometry is computed in display space at draw time (so it survives any
    layout change, log axes, and the 2x export): thickness and corner radius
    are in logical pixels, the baseline end stays square.
    """

    def __init__(self, pos: float, value: float, base: float, thickness_px: float, radius_px: float,
                 horizontal: bool, **kw):
        super().__init__(**kw)
        self._geom = (pos, value, base, thickness_px, radius_px, horizontal)

    def get_transform(self):
        return matplotlib.transforms.IdentityTransform()

    def get_path(self):
        from matplotlib.path import Path as MPath

        pos, value, base, thickness_px, radius_px, horizontal = self._geom
        scale = self.figure.dpi / LOGICAL_DPI if self.figure is not None else 1.0
        trans = self.axes.transData
        half = thickness_px * scale / 2
        if horizontal:
            (b, c) = trans.transform((base, pos))
            (v, _) = trans.transform((value, pos))
        else:
            (c, b) = trans.transform((pos, base))
            (_, v) = trans.transform((pos, value))
        sgn = 1.0 if v >= b else -1.0
        r = min(radius_px * scale, half, abs(v - b))
        # (along, across) outline: baseline square, rounded corners at the data end
        pts = [(b, c - half), (v - sgn * r, c - half), (v, c - half), (v, c - half + r),
               (v, c + half - r), (v, c + half), (v - sgn * r, c + half), (b, c + half), (b, c - half)]
        codes = [MPath.MOVETO, MPath.LINETO, MPath.CURVE3, MPath.CURVE3, MPath.LINETO, MPath.CURVE3,
                 MPath.CURVE3, MPath.LINETO, MPath.CLOSEPOLY]
        verts = pts if horizontal else [(a, bb) for (bb, a) in pts]
        return MPath(verts, codes)


def rounded_bars(ax, positions, values, color: str, theme: Theme, thickness_px: float = 18.0,
                 horizontal: bool = True, base: float = 0.0, radius_px: float = 4.0, zorder: float = 2):
    """Thin bars (<= 24 px) growing from one baseline with a 4 px rounded data end.

    On a log value axis pass a positive ``base``. Non-finite / non-positive-on-log
    values are skipped (the caption or table carries them). Axis limits are not
    updated: set them explicitly.
    """
    bars = []
    for pos, val in zip(positions, values):
        if val is None or not math.isfinite(val):
            continue
        bar = RoundedBar(pos, val, base, thickness_px, radius_px, horizontal, facecolor=color,
                         edgecolor="none", linewidth=0, zorder=zorder)
        ax.add_patch(bar)
        bars.append(bar)
    return bars


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def _optimize_png(buf: bytes, meta: dict[str, str], palette: int | None = None) -> bytes:
    """Re-encode a matplotlib PNG losslessly with maximum zlib effort and text metadata.

    ``palette`` (e.g. 64) quantizes flat-colour drawings (tile maps, schematics) to an
    8-bit palette with alpha; smooth field ramps must stay truecolour (the fast octree
    quantizer bands them to ~40 colours).
    """
    from PIL import Image, PngImagePlugin  # noqa: PLC0415 - Pillow only where a PNG is written

    img = Image.open(io.BytesIO(buf))
    img.load()
    if palette:
        img = img.convert("RGBA").quantize(colors=palette, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    info = PngImagePlugin.PngInfo()
    for k, v in meta.items():
        info.add_text(k, v)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True, pnginfo=info)
    return out.getvalue()


def save_figure(fig, path: Path, meta: dict[str, str] | None = None, fmt: str = "png", *, palette: int | None = None) -> Path:
    """Write ``fig`` to ``path`` and close it: a 2x optimized PNG, a matplotlib SVG, or — when
    ``fig`` is a string — that SVG text verbatim (svgkit output)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(meta or {})
    if isinstance(fig, str):
        path.write_text(fig, encoding="utf-8")
        return path
    if fmt == "svg":
        fig.savefig(path, format="svg", bbox_inches="tight", pad_inches=0.08,
                    metadata={"Title": meta.get("Title", path.stem), "Date": None})
    else:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=LOGICAL_DPI * EXPORT_SCALE, bbox_inches="tight", pad_inches=0.08)
        path.write_bytes(_optimize_png(buf.getvalue(), meta, palette))
    plt.close(fig)
    return path


def _frame_image(fig, scale: float):
    """Render ``fig`` at ``scale`` × LOGICAL_DPI as a Pillow RGBA image (figure left open)."""
    from PIL import Image  # noqa: PLC0415

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=LOGICAL_DPI * scale, bbox_inches=None)
    img = Image.open(buf)
    img.load()
    return img.convert("RGBA")


def _durations(duration_ms: int | Sequence[int], n: int) -> list[int]:
    """One duration per frame: a single value repeated, or a storyboard list (padded with its last value)."""
    if isinstance(duration_ms, (list, tuple)):
        d = [int(v) for v in duration_ms][:n]
        return d + [d[-1] if d else 100] * (n - len(d))
    return [int(duration_ms)] * n


def _rest_on_still(images: list, durations: list[int], still_frame: int, plays: int) -> tuple[list, list[int]]:
    """The loop policy: every play ends on the designed still, held ``REST_HOLD_MS``.

    When the still is the last frame its duration is raised to the hold; otherwise a copy of the
    still frame is appended with the hold, so playback stops on it after the last play. With
    ``plays=0`` (loop forever, the old behaviour) nothing is added.
    """
    if plays == 0 or not images:
        return images, durations
    if still_frame % len(images) == len(images) - 1:
        return images, durations[:-1] + [max(durations[-1], REST_HOLD_MS)]
    return images + [images[still_frame]], durations + [REST_HOLD_MS]


def _flatten(images: list, surface: str) -> list:
    """RGBA frames composited onto an opaque ``surface`` (RGB), so every frame can share one palette."""
    from PIL import Image  # noqa: PLC0415

    base = Image.new("RGBA", images[0].size, surface)
    return [Image.alpha_composite(base, im).convert("RGB") for im in images]


def _shared_palette(flat: list, colors: int):
    """One palette for every frame, built from a montage of up to ~8 evenly spaced frames."""
    from PIL import Image  # noqa: PLC0415

    w, h = flat[0].size
    sample = flat[:: max(1, len(flat) // 8)]
    montage = Image.new("RGB", (w, h * len(sample)))
    for i, im in enumerate(sample):
        montage.paste(im, (0, i * h))
    master = montage.quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    return [im.quantize(palette=master, dither=Image.Dither.NONE) for im in flat]


def _save_gif(path: Path, images: list, durations: list[int], *, surface: str, plays: int) -> Path:
    """A GIF (<= 128 colours, no dithering) flattened onto ``surface``; ``plays`` per the loop policy."""
    g = _shared_palette(_flatten(images, surface), 128)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    kw = {} if plays == 1 else {"loop": 0 if plays == 0 else plays - 1}
    g[0].save(path, format="GIF", save_all=True, append_images=g[1:], duration=durations, optimize=True,
              disposal=1, **kw)
    if path.stat().st_size > 1024 * 1024:
        print(f"  note  {path.name} is {path.stat().st_size / 1024:.0f} KB (> 1 MB): reduce to 36 frames before touching resolution or colours (DESIGN §5.0)")
    return path


def write_frames(frames: Sequence, stem_anim: Path, stem_still: Path, *, theme_name: str, still_frame: int = 0,
                 duration_ms: int | Sequence[int] = 100, gif: Path | None = None, meta: dict[str, str] | None = None,
                 frames_limit: int | None = None, plays: int = ANIM_PLAYS, gif_surface: str | None = None) -> list[Path]:
    """The APNG / still / GIF writer (Pillow imported here, never at module level).

    ``frames`` is a list of matplotlib figures drawn at 1x and 800 px wide (DESIGN §5.0);
    at most ``MAX_FRAMES``. Writes ``stem_anim`` (an APNG stored as .png), ``stem_still`` (frame
    ``still_frame`` at 2x, transparent, through the PNG optimiser) and, when ``gif`` is given, a
    README GIF with <= 128 colours and no dithering. Every figure is closed afterwards.
    ``duration_ms`` is one value or one per frame (a storyboard's holds).

    Loop policy: the APNG and the GIF play ``plays`` times (default ``ANIM_PLAYS`` = 3; ``0`` =
    forever) and every play ends on the designed still held ``REST_HOLD_MS`` (appended as one
    extra frame when ``still_frame`` is not the last), so playback stops on the still.

    The animation frames are flattened onto the theme surface and share **one** 8-bit palette
    (built from a montage of sample frames): Pillow's APNG writer cannot composite palette
    frames whose palettes differ, and a shared palette can only be built from opaque RGB — so
    the APNG and GIF are opaque while the designed still keeps its alpha. The GIF is flattened
    onto ``gif_surface`` when given (``render_variants`` passes ``README_SURFACE[theme]``,
    github.com's page colour), else onto the theme surface.
    """
    from PIL import PngImagePlugin  # noqa: PLC0415

    frames = list(frames)
    if frames_limit:
        frames = frames[:frames_limit]
    if not frames:
        raise ValueError("write_frames: no frames")
    if len(frames) > MAX_FRAMES:
        raise ValueError(f"write_frames: {len(frames)} frames; the budget is {MAX_FRAMES} (DESIGN §5.0)")
    still_frame = max(0, min(still_frame, len(frames) - 1))
    stem_anim, stem_still = Path(stem_anim), Path(stem_still)
    stem_anim.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(meta or {})
    # the designed still at 2x, straight from its figure (before the frames are rasterised)
    still_buf = io.BytesIO()
    frames[still_frame].savefig(still_buf, format="png", dpi=LOGICAL_DPI * EXPORT_SCALE, bbox_inches=None)
    stem_still.write_bytes(_optimize_png(still_buf.getvalue(), {**meta, "Title": stem_still.stem}))
    durations = _durations(duration_ms, len(frames))
    images = [_frame_image(f, 1.0) for f in frames]
    for f in frames:
        plt.close(f)
    w, _h = images[0].size
    if w != ANIM_WIDTH_PX:
        print(f"  note  {stem_anim.name}: frames are {w} px wide (DESIGN §5.0 asks for {ANIM_WIDTH_PX}); the still is 2x")
    images, durations = _rest_on_still(images, durations, still_frame, plays)
    surface = _theme(theme_name).surface
    pal = _shared_palette(_flatten(images, surface), 255)
    info = PngImagePlugin.PngInfo()
    for k, v in {**meta, "Title": stem_anim.stem}.items():
        info.add_text(k, v)
    pal[0].save(stem_anim, format="PNG", save_all=True, append_images=pal[1:], duration=durations, loop=plays,
                optimize=True, pnginfo=info, disposal=0, blend=0)
    out = [stem_anim, stem_still]
    if gif is not None:
        out.append(_save_gif(Path(gif), images, durations, surface=gif_surface or surface, plays=plays))
    return out


def write_gif(frames: Sequence, path: Path, *, theme_name: str, duration_ms: int | Sequence[int] = 100,
              frames_limit: int | None = None, plays: int = ANIM_PLAYS, still_frame: int = -1,
              surface: str | None = None) -> Path:
    """A README GIF alone (<= 128 colours, no dithering) for an animated SVG whose site form is vector.

    Same rasterisation as :func:`write_frames` (1x, flattened onto ``surface`` or the theme surface,
    one palette from a montage) and the same loop policy (``plays``, resting on ``still_frame``,
    by default the last frame), without the APNG and the raster still: the spec's still is its SVG still.
    """
    frames = list(frames)[: frames_limit or None]
    if not frames or len(frames) > MAX_FRAMES:
        raise ValueError(f"write_gif: {len(frames)} frames; the budget is 1..{MAX_FRAMES} (DESIGN §5.0)")
    durations = _durations(duration_ms, len(frames))
    images = [_frame_image(f, 1.0) for f in frames]
    for f in frames:
        plt.close(f)
    still_frame = still_frame % len(images)
    images, durations = _rest_on_still(images, durations, still_frame, plays)
    return _save_gif(Path(path), images, durations, surface=surface or _theme(theme_name).surface, plays=plays)


def write_crop(src: Path, dst: Path, box: tuple[float, float, float, float], meta: dict[str, str] | None = None) -> Path:
    """Write the pixel box (x, y, w, h) of a rendered PNG, or the sub-viewBox of an SVG, as ``dst``."""
    src, dst = Path(src), Path(dst)
    if src.suffix == ".svg":
        import svgkit  # noqa: PLC0415

        dst.write_text(svgkit._crop_svg(src.read_text(encoding="utf-8"), box), encoding="utf-8")
        return dst
    from PIL import Image  # noqa: PLC0415

    x, y, w, h = (int(round(v)) for v in box)
    img = Image.open(src)
    img.load()
    out = io.BytesIO()
    img.crop((x, y, x + w, y + h)).save(out, format="PNG")
    dst.write_bytes(_optimize_png(out.getvalue(), dict(meta or {})))
    return dst


def render_variants(draw: Callable[[object, Theme], object], data: object, out_stem: Path,
                    meta: dict[str, str] | None = None, fmt: str = "png", *, spec=None,
                    crops: dict[str, tuple[float, float, float, float]] | None = None,
                    frames_limit: int | None = None) -> list[Path]:
    """Draw ``data`` once per theme and write every variant of the spec.

    ``draw`` may return a matplotlib figure (PNG / SVG), an SVG string (written verbatim;
    for a two-layer animation the still is derived with ``svgkit.still_of``), or a list of
    figures (the APNG / still / GIF set). ``crops`` = {crop: box} also writes
    ``<stem>-<crop>-<theme>.<ext>`` from the rendered output.

    README GIFs (``extra["gif"]`` and ``extra["readme_frames"]``) are flattened onto
    ``README_SURFACE[theme]`` (github.com's page colour) unless the spec sets ``extra["gif_surface"]``;
    an SVG animation's README frames rest on ``extra["readme_still_frame"]`` (default: the last).
    """
    import registry  # noqa: PLC0415

    out_stem = Path(out_stem)
    out_dir = out_stem.parent.parent if spec is not None and getattr(spec, "subdir", "") else out_stem.parent
    paths: list[Path] = []
    for theme in THEMES:
        with use(theme):
            result = draw(data, theme)
        if isinstance(result, str):
            main = registry.main_file(spec, theme.name, out_dir) if spec is not None else Path(f"{out_stem}-{theme.name}.svg")
            paths.append(save_figure(result, main, meta, "svg"))
            if spec is not None and registry.is_animated(spec):
                import svgkit  # noqa: PLC0415

                still = registry.still_file(spec, theme.name, out_dir)
                still.write_text(svgkit.still_of(result), encoding="utf-8")
                paths.append(still)
            rf = spec.extra.get("readme_frames") if spec is not None else None
            if rf is not None and spec.extra.get("readme_fmt") == "gif" and "README.md" in spec.pages:
                with use(theme):
                    frames = rf(data, theme)
                rd = spec.extra.get("readme_duration_ms", 100)
                paths.append(write_gif(frames, registry.readme_file(spec, theme.name, out_dir), theme_name=theme.name,
                                       duration_ms=rd(data) if callable(rd) else rd, frames_limit=frames_limit,
                                       still_frame=spec.extra.get("readme_still_frame", -1),
                                       surface=spec.extra.get("gif_surface", README_SURFACE[theme.name])))
        elif isinstance(result, (list, tuple)):
            if spec is not None:
                anim = registry.main_file(spec, theme.name, out_dir)
                still = registry.still_file(spec, theme.name, out_dir)
                gif = registry.gif_file(spec, theme.name, out_dir)
                sf = getattr(spec, "still_frame", 0)
                dur = spec.extra.get("duration_ms", 100)
                dur = [int(v) for v in dur] if isinstance(dur, (list, tuple)) else int(dur)
            else:
                anim, still, gif, sf, dur = Path(f"{out_stem}-anim-{theme.name}.png"), Path(f"{out_stem}-still-{theme.name}.png"), None, 0, 100
            gs = spec.extra.get("gif_surface", README_SURFACE[theme.name]) if spec is not None else None
            paths += write_frames(result, anim, still, theme_name=theme.name, still_frame=sf, duration_ms=dur, gif=gif,
                                  meta=meta, frames_limit=frames_limit, gif_surface=gs)
        else:
            main = Path(f"{out_stem}-{theme.name}.{fmt}")
            paths.append(save_figure(result, main, meta, fmt, palette=(spec.extra.get("png_palette") if spec is not None else None)))
            for crop, box in (crops or {}).items():
                if box is None:
                    continue
                parent_name = out_stem.name
                dst = out_stem.parent / f"{parent_name}-{crop}-{theme.name}.{fmt}"
                paths.append(write_crop(main, dst, box, meta))
    return paths
