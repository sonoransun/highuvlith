#!/usr/bin/env python3
"""D2 · D3 · D4 — the pipeline stage strip, the architecture layers and the power planes.

Scripted SVG (svgkit, standard library only → platform independent), light/dark pairs
with narrow twins, written to ``docs/assets/images/diagrams/``:

* ``pipeline-stages`` — seven stage boxes Source · Optics · Mask · Image · Film · Resist ·
  Metrics with the grade chip of the matrix row named in ``STAGE_ROWS`` (so a grade
  change reflows the strip), the three bypass paths (LIGA · interference · Talbot) and
  the Sources / Processes wing brackets;
* ``architecture-layers`` — front ends → ``highuvlith-py`` bindings → ``highuvlith-core``
  with its five blocks; ``CORE_BLOCKS`` is checked against ``crates/highuvlith-core/src/``;
* ``power-planes`` — the same watt in five planes (plasma → 2π → collector → IF →
  illuminator/mask/projection → wafer) with the factors of ``PLANE_FACTORS``, each
  labelled typical / illustrative or calibrated, as stated on ``sources/lpp.md`` and
  ``sources/dpp.md``.

    python docs/figures/diagrams/make_pipeline_diagrams.py            # write all six pairs
    python docs/figures/diagrams/make_pipeline_diagrams.py --check    # STAGE_ROWS resolve, CORE_BLOCKS == crate dirs
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "reference"))

import matrix_parse  # noqa: E402
import registry  # noqa: E402
import svgkit as K  # noqa: E402

REPO = registry.REPO
OUT = registry.IMAGES / "diagrams"
GENERATOR = "docs/figures/diagrams/make_pipeline_diagrams.py"
CORE_SRC = REPO / "crates" / "highuvlith-core" / "src"

# Type: these strips sit at the full 688 px page column (scale 0.72), so names take the base size
# (15.5 units -> 11 px), notes and labels the small size (14 -> 10 px), never less.
T_NAME = K.BASE + 1
T_BODY = K.BASE
T_NOTE = K.SMALL
T_CHIP = K.SMALL / 0.9  # chip text is 0.9 × the chip size (tokens.CHIP font_scale): 14 units, the 10 px floor

# ---------------------------------------------------------------------------
# D2 data: stage -> (two-word subtitle, matrix row whose headline grade is the chip)
# ---------------------------------------------------------------------------

STAGE_ROWS: dict[str, tuple[str, str]] = {
    "Source": ("sampled fill", "Illumination pupil fills"),
    "Optics": ("pupil + defocus", "Refractive projection optics (dry)"),
    "Mask": ("exact spectrum", "Exact thin-mask spectrum"),
    "Image": ("Hopkins / SOCS", "Hopkins imaging (factorized TCC/SOCS)"),
    "Film": ("standing waves", "Thin-film transfer matrix"),
    "Resist": ("bake · develop", "Volumetric (z-resolved) exposure"),
    "Metrics": ("CD · NILS · process window", "CD / ILS / NILS / MEEF metrics"),
}
#: Bypass paths that skip projection optics: label -> (matrix row, enters at stage)
BYPASS: dict[str, tuple[str, str]] = {
    "LIGA shadow print": ("LIGA / deep X-ray depth dose and exposure time", "Film"),
    "interference": ("Multi-beam interference / two-photon", "Resist"),
    "Talbot": ("Talbot / DTL / ATL proximity lithography", "Resist"),
}

# ---------------------------------------------------------------------------
# D3 data: core blocks -> the files/directories under crates/highuvlith-core/src/
# ---------------------------------------------------------------------------

CORE_BLOCKS: list[tuple[str, tuple[str, ...]]] = [
    ("Imaging", ("aerial.rs", "mask.rs", "metrics.rs", "math", "compute")),
    ("Optics & materials", ("optics", "materials", "thinfilm.rs")),
    ("Sources", ("source.rs", "source_models")),
    ("Process & deep layers", ("resist.rs", "volumetric.rs", "process.rs", "deep_xray.rs", "interference.rs",
                               "talbot.rs", "grayscale.rs", "ghost.rs")),
    ("Optimization & research", ("ilt.rs", "opc.rs", "sraf.rs", "double_patterning.rs", "dsa.rs", "stochastic.rs",
                                 "ptychography.rs", "quantum.rs", "mnsl.rs")),
]
#: Crate plumbing that no block claims (checked so the list stays complete).
CORE_INFRA = ("lib.rs", "error.rs", "types.rs", "io")
FRONT_ENDS = ("Python", "CLI", "GUI", "Notebooks")
TRAITS = ("LithographySource", "Optics", "Mask", "SimulationEngine")

# ---------------------------------------------------------------------------
# D4 data: planes and the factors between them, as stated on the source pages
# ---------------------------------------------------------------------------

PLANES = [
    ("Plasma / undulator", "drive power in"),
    ("Into 2π sr", "in-band emission"),
    ("Collector", "collected"),
    ("Intermediate focus", "at IF — the scanner hand-off"),
    ("Illuminator · mask · projection", "10 mirrors × mask"),
    ("Wafer", "at the wafer"),
]
#: (label, provenance word, source) between consecutive planes
PLANE_FACTORS = [
    ("× CE (6 % Sn)", "typical / illustrative", "sources/lpp.md § The light"),
    ("× Ω_c · η_c", "assumed (DPP)", "sources/dpp.md § The power chain"),
    ("× η = 250/1290 · f_étendue", "calibrated", "sources/lpp.md § The power chain"),
    ("× 0.70¹⁰ · 0.65", "illustrative", "sources/lpp.md § From source power to wafers per hour"),
    ("= dose × area / time", "throughput model 🔶", "sources/index.md § Throughput"),
]


# ---------------------------------------------------------------------------
# D2 — pipeline-stages
# ---------------------------------------------------------------------------


def _stage_chip_slug(stage: str) -> str:
    row = matrix_parse.find(STAGE_ROWS[stage][1])
    if row is None:
        raise SystemExit(f"STAGE_ROWS: no matrix row named {STAGE_ROWS[stage][1]!r}")
    return row.slug


def _wrap(text: str, size: float, width: float, weight: int = 400) -> list[str]:
    """Greedy word wrap on spaces (a ``·`` separator stays with the word before it)."""
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if cur and K.text_width(trial, size, weight) > width:
            lines.append(cur.removesuffix(" ·"))
            cur = "" if w == "·" else w  # a break at a separator drops it
        else:
            cur = trial
    lines.append(cur)
    return lines


def draw_pipeline(theme: str, narrow: bool = False) -> str:
    stages = list(STAGE_ROWS)
    bh = 96
    if not narrow:
        W, H = 960, 240
        s = K.Svg(W, H, theme, "The seven simulation stages", PIPELINE_ALT, generator=GENERATOR)
        gap, m = 8, 8  # 128-unit boxes: room for the widest chip ("Implemented", ~122 units)
        bw = (W - 2 * m - (len(stages) - 1) * gap) / len(stages)
        y0 = 36
        pos = {st: (m + i * (bw + gap), y0) for i, st in enumerate(stages)}
    else:
        W, H = 600, 368
        s = K.Svg(W, H, theme, "The seven simulation stages", PIPELINE_ALT, generator=GENERATOR)
        bw, gap, m = 132, 12, 12
        pos = {}
        for i, st in enumerate(stages[:4]):
            pos[st] = (m + i * (bw + gap), 40)
        for i, st in enumerate(stages[4:]):
            pos[st] = (m + (bw + gap) / 2 + i * (bw + gap), 196)
    # wing brackets
    def bracket(x1, x2, y, label):
        s.line(x1, y, x2, y, "hue:simulator", 1.6)
        s.line(x1, y, x1, y + 6, "hue:simulator", 1.6)
        s.line(x2, y, x2, y + 6, "hue:simulator", 1.6)
        s.text((x1 + x2) / 2, y - 6, label.upper(), size=T_NOTE, color="hue:simulator", weight=600, letter_spacing=0.6,
               halo=True)  # the narrow twin's bypass curves pass under the Processes label

    sx, sy = pos["Source"]
    bracket(sx, sx + bw, sy - 12, "Sources wing")
    fx, fy = pos["Film"]
    mx, my = pos["Metrics"]
    bracket(fx, mx + bw, fy - 12, "Processes wing")
    # boxes: name, one or two subtitle lines, the stage chip on the bottom edge
    for st in stages:
        x, y = pos[st]
        sub, _row = STAGE_ROWS[st]
        s.rect(x, y, bw, bh, fill=s.tint("hue:simulator", 0.06), stroke="axis", sw=1.0, rx=6)
        s.text(x + bw / 2, y + 24, st, size=T_NAME, color="ink", weight=600)
        for li, line in enumerate(_wrap(sub, T_NOTE, bw - 12)):
            s.text(x + bw / 2, y + 44 + li * 16, line, size=T_NOTE, color="ink2")
        K.chip(s, x + bw / 2, y + bh - 16, _stage_chip_slug(st), size=T_CHIP, anchor="middle")
    # arrows between consecutive boxes
    for a, b in zip(stages, stages[1:]):
        (xa, ya), (xb, yb) = pos[a], pos[b]
        if abs(ya - yb) < 1:
            s.line(xa + bw + 1, ya + bh / 2, xb - 2, yb + bh / 2, "ink2", 1.4, arrow="end")
        else:  # narrow: row wrap
            s.path(f"M{K.fmt(xa + bw / 2)},{K.fmt(ya + bh)} C{K.fmt(xa + bw / 2)},{K.fmt(ya + bh + 40)} "
                   f"{K.fmt(xb + bw / 2)},{K.fmt(yb - 40)} {K.fmt(xb + bw / 2)},{K.fmt(yb - 2)}", stroke="ink2", sw=1.4, arrow="end")
    # bypass paths: from under Source, curving below the row into Film / Resist; one legend line names them
    yb = (pos["Source"][1] + bh) + (18 if not narrow else 14)
    lead = "Dashed paths bypass projection optics:"
    if not narrow:
        ly = H - 14
        s.text(m, ly, lead, size=T_NOTE, anchor="start", color="ink2")
        lx = m + K.text_width(lead, T_NOTE) + 10
    else:
        ly = H - 38
        s.text(m, ly, lead, size=T_NOTE, anchor="start", color="ink2")
        ly += 26
        lx = m
    for i, (label, (row_name, enters)) in enumerate(BYPASS.items()):
        row = matrix_parse.find(row_name)
        if row is None:
            raise SystemExit(f"BYPASS: no matrix row named {row_name!r}")
        x1 = pos["Source"][0] + bw * (0.25 + 0.25 * i)
        y1 = pos["Source"][1] + bh
        ex, ey = pos[enters]
        x2 = ex + bw * (0.3 + 0.2 * i)
        y2 = ey + bh if not narrow else ey
        depth = yb + 12 * i + 8
        if not narrow:
            d = (f"M{K.fmt(x1)},{K.fmt(y1)} C{K.fmt(x1)},{K.fmt(depth + 22)} {K.fmt(x2)},{K.fmt(depth + 22)} "
                 f"{K.fmt(x2)},{K.fmt(y2 + 2)}")
        else:
            d = (f"M{K.fmt(x1)},{K.fmt(y1)} C{K.fmt(x1)},{K.fmt(y1 + 40)} {K.fmt(x2 - 60)},{K.fmt(y2 - 30)} "
                 f"{K.fmt(x2)},{K.fmt(y2 - 2)}")
        s.path(d, stroke="hue:simulator", sw=1.3, dash="5 4", arrow="end", opacity=0.9)
        cw = K.chip(s, lx, ly - 5, row.slug, size=T_NOTE, word=False)
        s.text(lx + cw + 6, ly, label, size=T_NOTE, anchor="start", color="ink2")
        lx += cw + 6 + K.text_width(label, T_NOTE) + 22
    return s.render()


PIPELINE_ALT = ("Seven stage boxes in a row, Source to Metrics, each with its grade chip, and three dashed bypass "
                "arrows for LIGA, interference and Talbot curving under the row into the film and resist stages.")
PIPELINE_CAPTION = ("<strong>Every simulation runs the same seven stages.</strong> Chips are the stage grades from the "
                    "capability matrix; the bypass paths skip projection optics. <em>Chips copied from the matrix.</em>")


# ---------------------------------------------------------------------------
# D3 — architecture-layers
# ---------------------------------------------------------------------------


def _module(f: str) -> str:
    """A crate entry as its Rust module name: ``aerial.rs`` -> ``aerial``, a directory -> ``math/``."""
    return f[:-3] if f.endswith(".rs") else f + "/"


def draw_architecture(theme: str, narrow: bool = False) -> str:
    longest = max(len(files) for _t, files in CORE_BLOCKS)
    step = 18  # module-list line step
    W, H = (960, 268 + 46 + longest * step) if not narrow else (600, 420)
    s = K.Svg(W, H, theme, "One physics crate, thin adapters", ARCH_ALT, generator=GENERATOR)
    m = 24 if not narrow else 12
    inner = W - 2 * m
    # tier 1: front ends
    y1, h1 = 26, 50
    n = len(FRONT_ENDS)
    gap = 12
    fw = (inner - (n - 1) * gap) / n
    s.eyebrow(m, y1 - 8, "Front ends", size=T_NOTE)
    for i, fe in enumerate(FRONT_ENDS):
        x = m + i * (fw + gap)
        s.rect(x, y1, fw, h1, fill=s.tint("hue:reference", 0.07), stroke="axis", sw=1.0, rx=6)
        s.text(x + fw / 2, y1 + h1 / 2 + 5.5, fe, size=T_NAME, color="ink", weight=600)
        s.line(x + fw / 2, y1 + h1 + 1, x + fw / 2, y1 + h1 + 26, "ink2", 1.3, arrow="end")
    # tier 2: bindings
    y2, h2 = y1 + h1 + 28, 42
    s.rect(m, y2, inner, h2, fill=s.tint("brand:violet600", 0.10), stroke="brand:violet600", sw=1.0, rx=6)
    s.text(m + 12, y2 + h2 / 2 + 5.5, "highuvlith-py — PyO3 bindings (highuvlith._native) · the CLI and GUI link the core directly" if not narrow
           else "highuvlith-py — PyO3 bindings · CLI and GUI link the core", size=T_BODY if not narrow else K.LABEL,
           anchor="start", color="ink", weight=500)
    s.line(W / 2, y2 + h2 + 1, W / 2, y2 + h2 + 32, "ink2", 1.3, arrow="end")
    traits = " · ".join(TRAITS) if not narrow else " · ".join(TRAITS[:2]) + " · …"
    s.text(W / 2 + 8, y2 + h2 + 21, traits, size=T_NOTE, anchor="start", color="ink2", italic=True)
    # tier 3: core
    y3 = y2 + h2 + 36
    h3 = H - y3 - 12
    s.rect(m, y3, inner, h3, fill=s.tint("hue:simulator", 0.05), stroke="hue:simulator", sw=1.2, rx=8)
    s.eyebrow(m + 12, y3 + 21, "highuvlith-core — every physics computation", size=T_NOTE, color="hue:simulator")
    nb = len(CORE_BLOCKS)
    if not narrow:
        bw = (inner - 24 - (nb - 1) * gap) / nb
        for i, (title, files) in enumerate(CORE_BLOCKS):
            x = m + 12 + i * (bw + gap)
            y = y3 + 34
            bh = h3 - 46
            s.rect(x, y, bw, bh, fill="surface", stroke="axis", sw=1.0, rx=5)
            tl = _wrap(title.replace(" & ", " &\u00a0"), T_BODY, bw - 16, 600)
            tl = [t.replace("\u00a0", " ") for t in tl]
            if len(tl) == 1 and " & " in title:  # keep every block's title two lines tall: name, then "& …"
                head, tail = title.split(" & ", 1)
                tl = [head + " &", tail]
            for li, line in enumerate(tl):
                s.text(x + 9, y + 22 + li * 18, line, size=T_BODY, anchor="start", color="ink", weight=600)
            for j, f in enumerate(files):
                s.text(x + 9, y + 70 + j * step, _module(f), size=T_NOTE, anchor="start", color="ink2", mono=True)
    else:
        cols = 2
        bw = (inner - 24 - gap) / cols
        bh = (h3 - 46 - gap * 2) / 3
        for i, (title, files) in enumerate(CORE_BLOCKS):
            x = m + 12 + (i % cols) * (bw + gap)
            y = y3 + 34 + (i // cols) * (bh + gap)
            s.rect(x, y, bw, bh, fill="surface", stroke="axis", sw=1.0, rx=5)
            s.text(x + 9, y + 22, title, size=T_BODY, anchor="start", color="ink", weight=600)
            s.text(x + 9, y + 44, ", ".join(_module(f).rstrip("/") for f in files[:3]) + (" …" if len(files) > 3 else ""),
                   size=T_NOTE, anchor="start", color="ink2", mono=True)
    return s.render()


ARCH_ALT = ("Three tiers: four front ends (Python, CLI, GUI, Notebooks) above the PyO3 bindings crate, above the "
            "highuvlith-core crate with five labelled blocks: imaging, optics and materials, sources, process and deep "
            "layers, optimization and research.")
ARCH_CAPTION = ("<strong>One physics crate, thin adapters.</strong> Front ends call the bindings; the bindings call the "
                "core; nothing in a front end computes physics. <em>Schematic of the crate layout; no model badge.</em>")


# ---------------------------------------------------------------------------
# D4 — power-planes
# ---------------------------------------------------------------------------


def draw_power_planes(theme: str, narrow: bool = False) -> str:
    W, H = (960, 318) if not narrow else (600, 588)
    s = K.Svg(W, H, theme, "The same watt, five planes", PLANES_ALT, generator=GENERATOR)
    m = 12
    n = len(PLANES)
    names = [("Plasma or", "undulator"), ("Into 2π sr",), ("Collector",), ("Intermediate", "focus"),
             ("Illuminator ·", "mask ·", "projection"), ("Wafer",)]
    bh = 92
    if not narrow:
        gap = 30
        bw = (W - 2 * m - (n - 1) * gap) / n
        pos = [(m + i * (bw + gap), 112) for i in range(n)]
    else:
        gap = 40
        bw = (W - 2 * m - 2 * gap) / 3
        pos = [(m + (i % 3) * (bw + gap), 112 + (i // 3) * 250) for i in range(n)]
    s.eyebrow(m, 22, "Where the watts are counted — the convention name under each plane" if not narrow
              else "Where the watts are counted", size=T_NOTE)
    for i, ((name, note), lines, (x, y)) in enumerate(zip(PLANES, names, pos)):
        hot = i == 3  # intermediate focus: the plane every scanner number is quoted at
        s.rect(x, y, bw, bh, fill=s.tint("hue:simulator", 0.12 if hot else 0.05), stroke="hue:simulator" if hot else "axis",
               sw=1.4 if hot else 1.0, rx=6)
        y_name = y + bh / 2 - 8 - (len(lines) - 1) * 8.5 + 5.5
        for li, line in enumerate(lines):
            s.text(x + bw / 2, y_name + li * 17, line, size=T_BODY, color="ink", weight=600)
        s.text(x + bw / 2, y + bh - 10, note if len(note) < 22 else note.split(" — ")[0], size=T_NOTE, color="ink2", italic=True)
    # factors: the value on one line, its provenance word under it; even gaps label above the row, odd gaps below
    for i, (label, prov, _src) in enumerate(PLANE_FACTORS):
        (xa, ya), (xb, yb2) = pos[i], pos[i + 1]
        col = "hue:simulator" if prov.startswith("calibrated") else "ink2"
        if abs(ya - yb2) < 1:
            s.line(xa + bw + 1, ya + bh / 2, xb - 2, yb2 + bh / 2, "ink2", 1.3, arrow="end")
            cx = (xa + bw + xb) / 2
            if i % 2 == 0:
                ty = ya - 40
                s.line(cx, ty + 22, cx, ya + bh / 2 - 6, "axis", 0.8, opacity=0.8)
            else:
                ty = ya + bh + 28
                s.line(cx, ya + bh / 2 + 6, cx, ty - 14, "axis", 0.8, opacity=0.8)
            anchor = "middle"
            tx = cx
            if K.text_width(label, T_NOTE) / 2 + cx > W - m:  # the last factor: end-anchored at the margin
                anchor, tx = "end", W - m
            s.text(tx, ty, label, size=T_NOTE, color=col, anchor=anchor, halo=True)
            s.text(tx, ty + 17, prov, size=T_NOTE, color=col, anchor=anchor, italic=True, halo=True)
        else:
            x_out, x_in = xa + bw * 0.75, xb + bw * 0.25
            s.path(f"M{K.fmt(x_out)},{K.fmt(ya + bh)} C{K.fmt(x_out)},{K.fmt(ya + bh + 90)} "
                   f"{K.fmt(x_in)},{K.fmt(yb2 - 90)} {K.fmt(x_in)},{K.fmt(yb2 - 2)}", stroke="ink2", sw=1.3, arrow="end")
            # the row wrap: the curve leaves on the right, so the label sits clear of it on the left
            s.text(m, ya + bh + 30, label, size=T_NOTE, color=col, anchor="start")
            s.text(m, ya + bh + 47, prov, size=T_NOTE, color=col, italic=True, anchor="start")
    foot = ("Factors are illustrative orders of magnitude; η = 250/1290 is calibrated to a reported pair "
            "(NXE:3400B: 21.5 kW × 6 % → 250 W at IF). Wafer-side losses belong to the throughput model.")
    lines = _wrap(foot, T_NOTE, W - 2 * m)
    for li, line in enumerate(lines):
        s.text(m, H - 10 - (len(lines) - 1 - li) * 18, line, size=T_NOTE, anchor="start", color="ink2")
    return s.render()


PLANES_ALT = ("Six boxes in a row from plasma or undulator through into-2π, collector, intermediate focus and the "
              "illuminator-mask-projection train to the wafer, with the multiplicative factor between each pair labelled "
              "typical, assumed, calibrated or illustrative.")
PLANES_CAPTION = ("<strong>The same watt, five planes.</strong> Numbers on this site always say which plane they are in; "
                  "factors are illustrative orders of magnitude, η is calibrated to a reported pair. "
                  "<em>Schematic; no model badge.</em>")


# ---------------------------------------------------------------------------
# Registration, generation, check
# ---------------------------------------------------------------------------


def gen_pipeline() -> list[Path]:
    return K.write_pair("pipeline-stages", lambda t: draw_pipeline(t), OUT, narrow=lambda t: draw_pipeline(t, narrow=True))


def gen_architecture() -> list[Path]:
    return K.write_pair("architecture-layers", lambda t: draw_architecture(t), OUT, narrow=lambda t: draw_architecture(t, narrow=True))


def gen_power_planes() -> list[Path]:
    return K.write_pair("power-planes", lambda t: draw_power_planes(t), OUT, narrow=lambda t: draw_power_planes(t, narrow=True))


registry.register(registry.AssetSpec(
    name="pipeline-stages", kind="strip", group="diagrams", subdir="diagrams", fmt="svg", narrow=True,
    alt=PIPELINE_ALT, caption=PIPELINE_CAPTION,
    pages=("pipeline.md", "simulator/index.md", "processes/index.md", "README.md"),
    hero_on=("simulator/index.md",), generator=gen_pipeline, platform_independent=True,
    extra={"width": {"README.md": 820}},  # README <picture> width (DESIGN §6.2; INT late-binding edit)
), module="make_pipeline_diagrams.py")

registry.register(registry.AssetSpec(
    name="architecture-layers", kind="schematic", group="diagrams", subdir="diagrams", fmt="svg", narrow=True,
    alt=ARCH_ALT, caption=ARCH_CAPTION,
    pages=("architecture.md", "extending.md", "README.md"), hero_on=("architecture.md", "extending.md"),
    generator=gen_architecture, platform_independent=True,
    extra={"width": {"README.md": 820}},  # README <picture> width (DESIGN §6.2; INT late-binding edit)
), module="make_pipeline_diagrams.py")

registry.register(registry.AssetSpec(
    name="power-planes", kind="schematic", group="diagrams", subdir="diagrams", fmt="svg", narrow=True,
    alt=PLANES_ALT, caption=PLANES_CAPTION,
    pages=("sources/index.md",), generator=gen_power_planes, platform_independent=True,
), module="make_pipeline_diagrams.py")


def check() -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    for stage, (_sub, row) in STAGE_ROWS.items():
        if matrix_parse.find(row) is None:
            errors.append(f"pipeline-stages: STAGE_ROWS[{stage!r}] names no matrix row: {row!r}")
    for label, (row, enters) in BYPASS.items():
        if matrix_parse.find(row) is None:
            errors.append(f"pipeline-stages: BYPASS[{label!r}] names no matrix row: {row!r}")
        if enters not in STAGE_ROWS:
            errors.append(f"pipeline-stages: BYPASS[{label!r}] enters unknown stage {enters!r}")
    if CORE_SRC.exists():
        listed = {f for _t, files in CORE_BLOCKS for f in files}
        present = {p.name for p in CORE_SRC.iterdir() if not p.name.startswith(".")}
        for f in sorted(listed - present):
            errors.append(f"architecture-layers: CORE_BLOCKS lists {f!r}, absent from crates/highuvlith-core/src/")
        for f in sorted(present - listed - set(CORE_INFRA)):
            errors.append(f"architecture-layers: crates/highuvlith-core/src/{f} is in no CORE_BLOCKS entry")
    else:
        warnings.append("architecture-layers: crates/highuvlith-core/src/ not found; CORE_BLOCKS not checked")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        e, w = check()
        for x in w:
            print("warning:", x)
        for x in e:
            print("error:", x)
        print(f"pipeline diagrams check: {len(e)} error(s), {len(w)} warning(s)")
        return 1 if e else 0
    only = [a for a in argv if not a.startswith("--")]
    for name, fn in (("pipeline-stages", gen_pipeline), ("architecture-layers", gen_architecture), ("power-planes", gen_power_planes)):
        if only and not any(o in name for o in only):
            continue
        for p in fn():
            print(f"wrote {registry.rel_to_repo(p)} ({p.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
