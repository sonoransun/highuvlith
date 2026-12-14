"""Every ``md_embed`` form emits paths relative to the embedding page's source file (DESIGN §4.6).

MkDocs rewrites only Markdown images; a raw ``<img>``/``<source>`` path (forms 2 and 3 and
their ``srcset`` / ``data-huv-still`` values) reaches github.com and lychee verbatim and
is resolved relative to the embedding file, so the registry writes ``assets/images/…``
from a root page, ``../assets/images/…`` from a nested page or a section index and
``docs/assets/images/…`` from the README; ``docs/hooks/page_kit.py`` re-roots the raw-HTML
paths for the site's directory URLs. These tests pin that convention (verified correct on
the branch; no writer change) with the round-trip invariant: resolving an emitted path
against the page's source directory lands exactly on a file of the spec.

Stdlib only (``registry.py`` imports nothing else); the test over the real registries
skips without matplotlib like the other figure tests.

The last section pins the shared figure kit of the dark-mode pass: the dark brand lift in
``svgkit``, the raster loop policy and README surface in ``style.write_frames``, the page
width class (``page_figsize`` / ``panel_grid``), ``pupil_disk`` and the label-size floor of
``check_figures.py --check`` (matplotlib / Pillow tests skip without them).
"""

from __future__ import annotations

import posixpath
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for sub in ("docs/figures", "docs/figures/reference", "docs/figures/sim"):
    p = str(ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import registry  # noqa: E402

ALT = "A fixture image showing one number, 42."
CAPTION = "<strong>Fixture.</strong> One detail. <em>Schematic, not to scale.</em>"

# (page argument, expected prefix of every asset path): a root page, a nested page, a
# section index, a deeper page (none exists today; proves the rule is general) and README.
PAGES = [
    ("optics.md", ""),
    ("history/euv.md", "../"),
    ("history/index.md", "../"),
    ("deep/er/page.md", "../../"),
    ("README.md", "docs/"),
]
DOCS_PAGES = [p for p in PAGES if p[0] != "README.md"]


def page_dir(page: str) -> str:
    """Repo-relative directory of the page's source file ('' for the README)."""
    return "" if page == "README.md" else posixpath.dirname(f"docs/{page}")


def resolve(page: str, url: str) -> str:
    """The repo-relative file ``url`` points at when resolved from ``page``'s source file."""
    clean = url.split("#", 1)[0].split("?", 1)[0]
    d = page_dir(page)
    return posixpath.normpath(posixpath.join(d, clean) if d else clean)


def _spec(name: str, **kw) -> registry.AssetSpec:
    base = dict(kind="figure", alt=ALT, caption=CAPTION, pages=("optics.md",), fmt="png", subdir="sim")
    base.update(kw)
    return registry.AssetSpec(name=name, **base)


FORMS = {
    # 1. static figure (Markdown images)
    "static": _spec("fx-static"),
    # 2. strip with a narrow twin (raw <picture> + srcset)
    "strip": _spec("fx-strip", kind="strip", fmt="svg", subdir="diagrams", narrow=True),
    # 3. animated raster (APNG; reduced-motion <source>, data-huv-still, GIF for the README)
    "apng": _spec("fx-focus", kind="anim", fmt="apng", subdir="sim/anim", extra={"gif": True}),
    # 4a. animated SVG, not strip-shaped (form 1 with -anim-/-still- names)
    "anim-svg": _spec("fx-wave", kind="anim", fmt="svg", subdir="diagrams", animated="svg"),
    # 4b. animated SVG, strip-shaped (form 2) — a spec *named* …-anim
    "anim-strip": _spec("fx-hero-anim", kind="strip", fmt="svg", subdir="diagrams", animated="svg", narrow=True),
    # a capture: one file, no theme pair
    "capture": _spec("fx-shot", kind="capture", fmt="png", subdir="gui"),
    # a static figure with a cache-bust query
    "bust": _spec("fx-bust", extra={"cache_bust": 7}),
}

_ATTR = re.compile(r"""\b(src|srcset|data-huv-still)="([^"]*)\"""")
_MD_IMG = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def emitted_paths(text: str) -> list[str]:
    """Every path the embed text carries: attributes (srcset split per candidate) and Markdown images."""
    out: list[str] = []
    for name, value in _ATTR.findall(text):
        if name == "srcset":
            out += [c.strip().split(" ")[0] for c in value.split(",") if c.strip()]
        else:
            out.append(value)
    out += _MD_IMG.findall(text)
    assert out, text
    return out


@pytest.mark.parametrize("form", list(FORMS))
@pytest.mark.parametrize("page,prefix", PAGES)
def test_every_path_is_relative_to_the_page_source_file(form, page, prefix):
    spec = FORMS[form]
    if page == "README.md" and form == "capture":
        pytest.skip("captures are docs-page assets")
    text = registry.md_embed(spec, page)
    files = {registry.rel_to_repo(f) for f in registry.all_files(spec).values()}
    for url in emitted_paths(text):
        assert not url.startswith("/") and "://" not in url, url
        assert url.startswith(prefix + "assets/images/" if page != "README.md" else "docs/assets/images/"), (page, url)
        assert resolve(page, url) in files, (page, url, resolve(page, url), sorted(files))


@pytest.mark.parametrize("page,prefix", DOCS_PAGES)
def test_form_2_src_and_srcset_follow_the_page(page, prefix):
    text = registry.md_embed(FORMS["strip"], page)
    for theme in registry.THEMES:
        assert (
            f'<picture><source media="(max-width: 600px)" srcset="{prefix}assets/images/diagrams/fx-strip-narrow-{theme}.svg">'
            f'<img class="huv-no-zoom" src="{prefix}assets/images/diagrams/fx-strip-{theme}.svg#gh-{theme}-mode-only" alt="{ALT}"></picture>'
        ) in text


@pytest.mark.parametrize("page,prefix", DOCS_PAGES)
def test_form_3_src_srcset_and_still_follow_the_page(page, prefix):
    text = registry.md_embed(FORMS["apng"], page)
    for theme in registry.THEMES:
        still = f"{prefix}assets/images/sim/anim/fx-focus-still-{theme}.png"
        assert (
            f'<picture><source media="(prefers-reduced-motion: reduce)" srcset="{still}">'
            f'<img class="huv-no-zoom huv-anim" src="{prefix}assets/images/sim/anim/fx-focus-anim-{theme}.png#gh-{theme}-mode-only" '
            f'alt="{ALT}" data-huv-still="{still}"></picture>'
        ) in text


@pytest.mark.parametrize("page,prefix", DOCS_PAGES)
def test_form_1_and_4_markdown_images_follow_the_page(page, prefix):
    text = registry.md_embed(FORMS["static"], page)
    for theme in registry.THEMES:
        assert f"![{ALT}]({prefix}assets/images/sim/fx-static-{theme}.png#gh-{theme}-mode-only)" in text
    text = registry.md_embed(FORMS["anim-svg"], page)
    for theme in registry.THEMES:
        assert f"![{ALT}]({prefix}assets/images/diagrams/fx-wave-anim-{theme}.svg#gh-{theme}-mode-only)" in text
    text = registry.md_embed(FORMS["anim-strip"], page)
    assert f'srcset="{prefix}assets/images/diagrams/fx-hero-narrow-light.svg"' in text
    assert f'src="{prefix}assets/images/diagrams/fx-hero-anim-light.svg#gh-light-mode-only"' in text


def test_form_5_readme_paths_are_repo_relative():
    text = registry.md_embed(FORMS["apng"], "README.md")
    assert text.splitlines() == [
        "<picture>",
        '  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/images/sim/anim/fx-focus-still-dark.png">',
        '  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/images/sim/anim/fx-focus-still-light.png">',
        '  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/images/sim/anim/fx-focus-anim-dark.gif">',
        f'  <img alt="{ALT}" width="800" src="docs/assets/images/sim/anim/fx-focus-anim-light.gif">',
        "</picture>",
    ]


def test_cache_bust_sits_between_path_and_fragment():
    text = registry.md_embed(FORMS["bust"], "history/euv.md")
    assert "](../assets/images/sim/fx-bust-light.png?v=7#gh-light-mode-only)" in text


def test_catalog_text_differs_per_page_depth():
    spec = _spec("fx-static", pages=("optics.md", "history/euv.md"))
    text = registry.catalog([spec])
    assert "<!-- fx-static -> optics.md -->" in text and "<!-- fx-static -> history/euv.md -->" in text
    assert "](assets/images/sim/fx-static-light.png#gh-light-mode-only)" in text
    assert "](../assets/images/sim/fx-static-light.png#gh-light-mode-only)" in text
    # the catalog's placeholder page for a spec with no pages yet behaves as a root page
    assert "](assets/images/sim/fx-static-light.png#gh-light-mode-only)" in registry.catalog([_spec("fx-static", pages=())])


def test_real_registries_round_trip_from_every_listed_page():
    """Every registered spec (both registries), every ``pages=`` entry, every emitted path."""
    pytest.importorskip("matplotlib")
    check_figures = pytest.importorskip("check_figures")
    specs = check_figures.load_all(verbose=False)
    assert specs
    seen = 0
    for spec in specs:
        files = {registry.rel_to_repo(f) for f in registry.all_files(spec).values()}
        for page in spec.pages:
            for url in emitted_paths(registry.md_embed(spec, page)):
                assert resolve(page, url) in files, (spec.name, page, url)
                seen += 1
    assert seen >= 94  # 47 baseline specs × 2 themes at least


# ---------------------------------------------------------------------------
# The shared figure kit (dark-mode pass): brand lift, loop policy, width class, label floor
# ---------------------------------------------------------------------------


def test_svgkit_lifts_the_deep_brand_hues_in_dark_only():
    import svgkit
    import tokens

    light = svgkit.Svg(900, 100, "light", "t", "d")
    dark = svgkit.Svg(900, 100, "dark", "t", "d")
    assert light.c("brand:violet600") == tokens.BRAND["violet600"]
    assert light.c("brand:cyan700") == tokens.BRAND["cyan700"]
    assert dark.c("brand:violet600") == tokens.BRAND["violet300"]
    assert dark.c("brand:cyan700") == tokens.BRAND["cyan300"]
    assert dark.c("brand:violet900") == tokens.BRAND["violet900"]  # only the two deep marks lift
    assert dark.c(tokens.BRAND["violet600"]) == tokens.BRAND["violet600"]  # a literal hex stays literal
    # the lifted marks read on the dark surface (the unlifted ones are 2.20:1 and 3.06:1)
    for key in ("brand:violet600", "brand:cyan700"):
        assert tokens.contrast_ratio(dark.c(key), dark.c("surface")) >= 4.5
    # and match the pupil stroke tokens.theme("dark") already lifts
    assert dark.c("brand:violet600") == dark.t["pupil_stroke"]["fill"]
    assert dark.c("brand:cyan700") == dark.t["pupil_stroke"]["coherent_core"]


def _acTL_num_plays(path: Path) -> tuple[int, int]:
    """(num_frames, num_plays) from an APNG's acTL chunk."""
    import struct

    data = path.read_bytes()
    i = data.index(b"acTL")
    return struct.unpack(">II", data[i + 4: i + 12])


def test_raster_animations_play_three_times_and_rest_on_the_still(tmp_path):
    pytest.importorskip("matplotlib")
    Image = pytest.importorskip("PIL.Image")
    import style

    from PIL import ImageSequence

    def frames(n):
        out = []
        with style.use(style.DARK):  # transparent figures, as make_all draws them
            for k in range(n):
                fig = style.plt.figure(figsize=(2.0, 1.0), dpi=style.LOGICAL_DPI)
                fig.text(0.5, 0.5, str(k), ha="center", va="center", fontsize=40)
                out.append(fig)
        return out

    def decoded(path):
        with Image.open(path) as im:
            return [(f.info.get("duration"), f.convert("RGB").tobytes()) for f in ImageSequence.Iterator(im)]

    # still in the middle: one rest frame is appended, holding REST_HOLD_MS
    a, s, g = tmp_path / "x-anim-dark.png", tmp_path / "x-still-dark.png", tmp_path / "x-anim-dark.gif"
    style.write_frames(frames(4), a, s, theme_name="dark", still_frame=1, duration_ms=[100, 200, 300, 400], gif=g,
                       gif_surface=style.README_SURFACE["dark"])
    n, plays = _acTL_num_plays(a)
    assert (n, plays) == (5, style.ANIM_PLAYS) == (5, 3)
    seq = decoded(a)
    assert [d for d, _ in seq] == [100, 200, 300, 400, style.REST_HOLD_MS]
    assert seq[-1][1] == seq[1][1] != seq[0][1]  # the appended frame is the designed still
    assert seq[0][1][:3] == bytes((0x20, 0x1E, 0x29))  # the APNG sits on the site's dark surface
    with Image.open(g) as im:
        assert im.info["loop"] == style.GIF_LOOP == 2  # NETSCAPE repeats after the first play
        assert im.n_frames == 5
        assert im.convert("RGB").getpixel((1, 1)) == (0x0D, 0x11, 0x17)  # github.com dark, not #201e29
    # still last: no extra frame, its hold is raised; plays=0 restores loop-forever
    style.write_frames(frames(3), a, s, theme_name="dark", still_frame=2, duration_ms=100)
    assert _acTL_num_plays(a) == (3, 3)
    assert [d for d, _ in decoded(a)] == [100, 100, style.REST_HOLD_MS]
    style.write_frames(frames(3), a, s, theme_name="dark", still_frame=0, plays=0)
    assert _acTL_num_plays(a) == (3, 0)


def test_page_width_class_and_panel_grid():
    pytest.importorskip("matplotlib")
    import style

    assert style.page_figsize(3.0) == (7.2, 3.0)
    assert style.page_figsize(3.0, width_in=9.6) == (7.2, 3.0)  # never wider than the column class
    assert style.page_figsize(2.4, panels=5) == (7.2, 4.8)  # five panels: two rows
    assert [style.panel_rows(n) for n in (1, 3, 4, 5, 6, 7)] == [1, 1, 2, 2, 2, 3]
    fig = style.plt.figure(figsize=style.page_figsize(2.4, panels=5))
    axes = style.panel_grid(fig, 5)
    assert len(axes) == 5
    fig.canvas.draw()
    top = [ax.get_position() for ax in axes[:3]]
    bottom = [ax.get_position() for ax in axes[3:]]
    assert all(b.y1 < t.y0 for b in bottom for t in top)
    # the short bottom row is centred under the top row
    assert abs((bottom[0].x0 + bottom[-1].x1) / 2 - (top[0].x0 + top[-1].x1) / 2) < 1e-6
    style.plt.close(fig)


def test_pupil_disk_draws_the_d5_palette():
    pytest.importorskip("matplotlib")
    np = pytest.importorskip("numpy")
    import style
    import tokens

    for theme in style.THEMES:
        fig, axes = style.plt.subplots(1, 3)
        pal = style.pupil_disk(axes[0], theme, sigma=0.7, support=1.7)
        style.pupil_disk(axes[1], theme, sigma=0.8, sigma_inner=0.5)
        y, x = np.mgrid[-1:1:41j, -1:1:41j]
        style.pupil_disk(axes[2], theme, fill=(x ** 2 + y ** 2 <= 0.36).astype(float))
        assert pal == tokens.theme(theme.name)["pupil"]
        faces = {style.matplotlib.colors.to_hex(p.get_facecolor()) for p in axes[0].patches}
        assert pal["fill"] in faces
        fig.canvas.draw()
        style.plt.close(fig)


def test_label_floor_measures_the_column_scale(tmp_path):
    pytest.importorskip("matplotlib")
    check_figures = pytest.importorskip("check_figures")
    spec = _spec("fx-labels", fmt="svg")
    svg = tmp_path / "a.svg"
    svg.write_text('<svg viewBox="0 0 960 300" width="960" height="300"><text font-size="14">a</text>'
                   '<text font-size="12.5">b</text></svg>', encoding="utf-8")
    eff, _how = check_figures.label_px(svg, spec)
    assert eff == pytest.approx(12.5 * 688 / 960)  # 8.96 px: under the 10 px SVG floor
    png = tmp_path / "b.png"
    import struct
    import zlib

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1440, 600, 8, 2, 0, 0, 0)) + chunk(b"IEND", b""))
    eff, _how = check_figures.label_px(png, _spec("fx-png", fmt="png"))
    assert eff == pytest.approx(8.5 * 100 / 72 * 688 / 720)  # a 7.2 in figure keeps 8.5 pt at 11.3 px
