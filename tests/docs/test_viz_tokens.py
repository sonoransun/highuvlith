"""``highuvlith.viz.style`` carries the same categorical series as ``docs/figures/tokens.py`` (DESIGN §4.1),
and the dark series still passes the checks it was chosen by.

The first test pins **exactly** the eight light and eight dark series hexes of the two copies
and nothing else: viz's surfaces (``#fcfcfb`` / ``#1a1a19``) are the library's own plotting
chrome and differ from ``tokens.THEMES`` by design, and viz has no grade colours.

The validation tests re-run the palette checks of the dark-mode pass (the numbers are in
``docs/figures/README.md``, "Dark theme"): every dark slot ≥ 4.2:1 on the dark page
``#201e29``, and adjacent slots ≥ ΔE 8 (OKLab × 100) under normal vision and simulated
protanopia, deuteranopia and tritanopia (Machado et al. 2009, full severity, linear sRGB).
A future palette change that fails them must be re-validated, not re-pinned.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "docs" / "figures") not in sys.path:
    sys.path.insert(0, str(ROOT / "docs" / "figures"))

import tokens  # noqa: E402

DARK_PAGE = "#201e29"
MIN_LINE_CONTRAST = 4.2
MIN_ADJACENT_DE = 8.0

#: Machado, Oliveira & Fernandes (2009), severity 1.0, applied to linear sRGB.
CVD = {
    "normal": None,
    "protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "tritanopia": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900)),
}


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _oklab(hex_color: str, matrix) -> tuple[float, float, float]:
    r, g, b = (_lin(c) for c in tokens.hex_to_rgb(hex_color))
    if matrix is not None:
        r, g, b = (min(1.0, max(0.0, row[0] * r + row[1] * g + row[2] * b)) for row in matrix)
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def _delta_e(a: str, b: str, matrix) -> float:
    return 100 * math.dist(_oklab(a, matrix), _oklab(b, matrix))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_viz_categorical_equals_tokens_series(theme):
    viz_style = pytest.importorskip("highuvlith.viz.style")
    assert tuple(viz_style.THEMES[theme]["categorical"]) == tuple(tokens.SERIES[theme])


def test_series_have_eight_slots():
    assert len(tokens.SERIES["light"]) == len(tokens.SERIES["dark"]) == 8


def test_dark_series_reads_as_lines_on_the_dark_page():
    ratios = [tokens.contrast_ratio(c, DARK_PAGE) for c in tokens.SERIES["dark"]]
    assert min(ratios) >= MIN_LINE_CONTRAST, [round(r, 2) for r in ratios]


@pytest.mark.parametrize("vision", list(CVD))
def test_dark_series_adjacent_slots_stay_apart(vision):
    series = tokens.SERIES["dark"]
    gaps = [_delta_e(a, b, CVD[vision]) for a, b in zip(series, series[1:])]
    assert min(gaps) >= MIN_ADJACENT_DE, [round(g, 1) for g in gaps]
