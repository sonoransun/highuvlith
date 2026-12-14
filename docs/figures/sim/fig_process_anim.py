"""Process sequences: from photon to pattern (flagship), LIGA exposure to development, LELE.

Every frame up to and including development is engine output (``compute()`` runs the engine
once; the physical asserts live there, so ``make_all.py --verify --only photon-to-pattern``
exercises them without drawing). The engine stops at the developed resist (capability matrix:
"Etch and pattern transfer" 🗺️ Planned), so every etch, strip or electroplating stage here is a
**schematic**: an idealised vertical transfer of the engine's developed profile, drawn hatched
with dashed outlines and labelled "schematic — not modelled" on every frame that shows it.

* ``photon-to-pattern-anim`` — the canonical process scene of ``fig_deep`` (F₂ 157.63 nm, NA
  0.75, σ 0.7, 150 nm lines on a 300 nm pitch, 150 nm of the default resist on Si) at
  16 mJ/cm², the dose at which this illustrative resist clears its spaces with no development
  warning, walked through nine stages: pupil fill → mask orders in the pupil → aerial image
  through focus → standing waves in the film → latent image → bake → level-set development →
  schematic etch → schematic strip. The site form is a two-layer animated SVG (one raster
  animation per page is the budget and ``pipeline.md`` already autoplays one); the README form
  is a GIF drawn from the same data (``extra["readme_frames"]``).
* ``liga-exposure-sequence`` — a LIGA bending-magnet exposure of 500 µm PMMA accumulating over
  the engine's absolute exposure time; the threshold-developable region deepens with the dose,
  then the engine's developed depth map; electroforming drawn as a schematic.
* ``lele-sequence`` — litho-etch-litho-etch of 38 nm lines at 76 nm pitch (dry ArF NA 0.93):
  both exposures and the printed union from ``simulate_lele``; the two etches are schematic.
"""

from __future__ import annotations

import base64

import re

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Circle, Rectangle

import style as S
import tokens
from common import FigureSpec, native, register

F2_NM = 157.63

# ---------------------------------------------------------------------------
# The scene (fig_deep's canonical process scene at a clearing dose)
# ---------------------------------------------------------------------------

PP_CD, PP_PITCH, PP_NA, PP_SIGMA = 150.0, 300.0, 0.75, 0.7
PP_DOSE, PP_NZ, PP_GRID = 16.0, 48, 128
PP_PEB_XY, PP_PEB_Z = 20.0, 10.0
PP_T_DEV, PP_RATE_RATIO, PP_INHIB_NM = 30.0, 0.3, 15.0
PP_FOCUS = (0.0, 150.0, 300.0, 0.0, -150.0, -300.0, 0.0)  # the aerial stage's through-focus sweep (nm)
PP_BAKE_FRAC = (0.25, 0.5, 1.0)                           # bake time fractions: σ ∝ √t
PP_DEV_FRAMES = 10
PP_ETCH_NM = 80.0                                          # schematic trench depth (illustrative, not computed)
PP_SUBSTRATE_NM = 110.0                                    # substrate drawn below the resist

STAGES = (
    # key, rail label, title, ((chip label, matrix row glyph slug), ...), schematic?
    ("pupil", "pupil", "(a) Illumination: the source fills the pupil", (("illumination pupil fill", "implemented"),), False),
    ("mask", "mask", "(b) Mask: diffraction orders enter the pupil", (("exact thin-mask spectrum", "implemented"),), False),
    ("aerial", "aerial", "(c) Aerial image, through focus", (("Hopkins imaging", "implemented"), ("defocus", "implemented")), False),
    ("film", "film", "(d) Light in the resist film: standing waves", (("thin-film transfer matrix", "implemented"), ("volumetric exposure", "simplified")), False),
    ("latent", "latent", "(e) Exposure: the latent image (Dill PAC)", (("volumetric exposure", "simplified"),), False),
    ("bake", "bake", "(f) Post-exposure bake smooths the standing waves", (("post-exposure bake", "implemented"),), False),
    ("develop", "develop", "(g) Development: the level-set front", (("3D development (level set)", "implemented"),), False),
    ("etch", "etch*", "(h) Etch — schematic, not modelled", (("etch and pattern transfer", "planned"),), True),
    ("strip", "strip*", "(i) Strip — schematic, not modelled", (("etch and pattern transfer", "planned"),), True),
)


SHORT = ("(a) Illumination", "(b) Mask orders", "(c) Aerial image", "(d) Standing waves", "(e) Latent image",
         "(f) Bake", "(g) Development", "(h) Etch", "(i) Strip")


def _sw_amplitude(col, z, period):
    """Amplitude of the standing-wave harmonic (period ``period``) in a depth profile, interior only."""
    sel = (z > 15.0) & (z < z[-1] - 15.0)
    zz = z[sel]
    c = col[sel] - np.polyval(np.polyfit(zz, col[sel], 2), zz)
    w = 2 * np.pi / period
    return 2 * float(np.hypot(np.mean(c * np.cos(w * zz)), np.mean(c * np.sin(w * zz))))


def _intervals(mask_row: np.ndarray, x: np.ndarray) -> list[tuple[float, float]]:
    """Runs of True in a periodic row as (x0, x1) cell-edge intervals."""
    dx = float(x[1] - x[0])
    out, start = [], None
    for i, v in enumerate(mask_row):
        if v and start is None:
            start = i
        if (not v or i == len(mask_row) - 1) and start is not None:
            end = i if not v else i + 1
            out.append((float(x[start] - dx / 2), float(x[end - 1] + dx / 2)))
            start = None
    return out


_PP_CACHE: dict = {}


def pp_compute(fast: bool):
    key = bool(fast)
    if key in _PP_CACHE:
        return _PP_CACHE[key]
    huv = native()
    import highuvlith.api as api  # noqa: PLC0415

    src = huv.SourceConfig.f2_laser(PP_SIGMA)
    optics = huv.OpticsConfig(numerical_aperture=PP_NA)
    mask = huv.MaskConfig.line_space(PP_CD, PP_PITCH)
    n = 64 if fast else PP_GRID
    nz = 24 if fast else PP_NZ
    grid = mask.commensurate_grid(n, 2 * PP_PITCH / n)
    res = huv.ResistConfig()
    fs = huv.FilmStackConfig()
    out: dict = {"wl": F2_NM, "na": PP_NA, "sigma": PP_SIGMA, "dose": PP_DOSE, "thickness": res.thickness_nm}

    # (a) the pupil fill and the engine's source-point count
    eng = huv.SimulationEngine(src, optics, mask, grid=grid, max_kernels=20)
    out["pupil"] = np.asarray(src.pupil_fill(161, 1.0), dtype=float).copy()
    out["n_source"] = int(len(eng.source_points()[0]))
    # (b) the exact mask spectrum: |c_m| / |c_0| of the orders m = -3..3 (order m sits at FFT index 2m: two periods)
    spec = np.asarray(mask.spectrum(grid))
    c0 = abs(spec[0, 0])
    out["orders"] = [(m, m * F2_NM / (PP_PITCH * PP_NA), float(abs(spec[0, (2 * m) % n]) / c0)) for m in range(-3, 4)]
    assert abs(out["orders"][4][2] - 2 / np.pi) < 1e-3, "50 % duty: |c1|/|c0| must be 2/π"
    out["mask_row"] = np.real(np.asarray(mask.rasterize(grid)))[n // 2].copy()
    # (c) the aerial cut through focus, clear-field normalised, and contrast vs focus
    clear = eng.clear_field_intensity()
    planes = eng.compute_through_focus([float(z) for z in PP_FOCUS])
    out["x_img"] = np.asarray(planes[0].x_nm, dtype=float).copy()
    out["cuts"] = [np.asarray(p.intensity)[n // 2] / clear for p in planes]
    out["contrast"] = [p.image_contrast() for p in planes]
    curve_z = np.linspace(-400.0, 400.0, 17 if fast else 33)
    out["curve_z"] = curve_z
    out["curve"] = np.array([p.image_contrast() for p in eng.compute_through_focus([float(z) for z in curve_z])])
    assert abs(out["contrast"][2] - out["contrast"][5]) < 0.01, "symmetric source: contrast symmetric in focus"
    assert out["contrast"][0] > out["contrast"][1] > out["contrast"][2], "contrast falls with defocus"
    # (d) the exposing intensity in the film: I_aer(x; z/n_r) · S(z), S = (n_r/n_0)|E(z)|² (the separable model)
    n_r, n_0 = fs.layers[0][2], fs.superstrate.real
    lat = huv.expose_volumetric(src, optics, mask, fs, res, grid, dose_mj_cm2=PP_DOSE, nz=nz, n_defocus_planes=4,
                                dose_steps=5)
    x, z = np.asarray(lat.x_nm, dtype=float).copy(), np.asarray(lat.z_nm, dtype=float).copy()
    out["x"], out["z"] = x, z
    zs = np.linspace(0.0, res.thickness_nm, 601)
    S_fine = (n_r / n_0) * np.asarray(fs.intensity_profile(F2_NM, list(zs)))
    S_z = (n_r / n_0) * np.asarray(fs.intensity_profile(F2_NM, list(z)))
    depth_planes = eng.compute_through_focus([float(zz / n_r) for zz in z])
    I_xz = np.array([np.asarray(p.intensity)[n // 2] / clear for p in depth_planes]) * S_z[:, None]
    period = F2_NM / (2 * n_r)
    maxima = zs[1:-1][(S_fine[1:-1] > S_fine[:-2]) & (S_fine[1:-1] >= S_fine[2:])]
    spacing = float(np.mean(np.diff(maxima)))
    assert abs(spacing - period) < 0.03 * period, f"standing-wave period {spacing:.1f} nm ≠ λ/2n = {period:.1f} nm"
    out.update(zs=zs, S=S_fine, maxima=maxima, period=period, n_r=n_r, I_xz=I_xz, R=fs.reflectance(F2_NM))
    # (e) the latent image (exposed fraction 1 − m) on the centre row
    mid = lat.values.shape[1] // 2
    out["latent"] = 1 - np.asarray(lat.values)[:, mid, :]
    # (f) the bake: exact Gaussian with σ ∝ √t at three times; the standing-wave harmonic must shrink monotonically
    a0 = _sw_amplitude(out["latent"].mean(axis=1), z, period)
    bakes, amps = [], []
    for f in PP_BAKE_FRAC:
        b = huv.peb_gaussian(lat, PP_PEB_XY * np.sqrt(f), vertical_nm=PP_PEB_Z * np.sqrt(f))
        field = 1 - np.asarray(b.values)[:, mid, :]
        bakes.append(field)
        amps.append(_sw_amplitude(field.mean(axis=1), z, period) / a0)
        baked = b
    closed = float(np.exp(-2 * np.pi ** 2 * PP_PEB_Z ** 2 / period ** 2))
    assert all(p > q for p, q in zip([1.0] + amps, amps)), f"bake does not smooth the standing wave monotonically: {amps}"
    assert abs(amps[-1] - closed) < 0.08, f"bake damping {amps[-1]:.3f} vs closed form {closed:.3f}"
    out.update(bakes=bakes, sw_amps=amps, sw_closed=closed)
    # (g) level-set development of the fully baked image; the developed region grows monotonically in time
    ls = huv.develop_level_set(baked, res, PP_T_DEV, surface_rate_ratio=PP_RATE_RATIO, inhibition_depth_nm=PP_INHIB_NM)
    times = np.linspace(0.0, PP_T_DEV, 6 if fast else PP_DEV_FRAMES)
    dev = [np.asarray(ls.developed(float(t)).values)[:, mid, :].astype(bool).copy() for t in times]
    areas = [int(d.sum()) for d in dev]
    assert areas[0] == 0 and all(a <= b for a, b in zip(areas, areas[1:])), f"developed area not monotone: {areas}"
    arr = np.asarray(ls.arrival_times.values)[:, mid, :]
    arr = np.where(np.isfinite(arr), arr, 1e9)
    i_space = int(np.argmin(np.abs(x - PP_PITCH / 2)))     # a space centre (x = +150 nm)
    dz = float(z[1] - z[0])
    cleared = [float((d[:, i_space]).sum() * dz) for d in dev]
    t_fine = np.linspace(0.0, PP_T_DEV, 61)
    front_fine = np.array([float((arr[:, i_space] <= t).sum() * dz) for t in t_fine])
    assert all(a <= b + 1e-9 for a, b in zip(cleared, cleared[1:])), "front depth not monotone in time"
    assert cleared[-1] >= res.thickness_nm - dz - 1e-6, "the space does not clear to the substrate"
    final = dev[-1]
    cd_frame = [None if c is None else float(c) for c in
                huv.VolumetricResult.from_array(final[:, None, :].astype(float).repeat(1, axis=1),
                                                (float(x[0] - (x[1] - x[0]) / 2), float(x[-1] + (x[1] - x[0]) / 2)),
                                                (-1.0, 1.0), (0.0, float(z[-1] + dz / 2))).cd_at_z(0.5)]
    # the engine's printed CD for the same run (one-call API): the frames must reproduce it slice by slice
    p = api.simulate_volumetric(src, optics, mask, huv.FilmStackConfig(), res, grid, dose_mj_cm2=PP_DOSE, nz=nz,
                                n_defocus_planes=4, dose_steps=5, peb="gaussian", peb_lateral_nm=PP_PEB_XY,
                                peb_vertical_nm=PP_PEB_Z, develop="level_set", dev_time_s=PP_T_DEV,
                                surface_rate_ratio=PP_RATE_RATIO, inhibition_depth_nm=PP_INHIB_NM)
    api_cd = [None if c is None else float(c) for c in p.developed_cd_nm]
    assert not p.notes, f"the clearing dose must not trip the development diagnostics: {p.notes}"
    k_mid = len(api_cd) // 2
    assert api_cd[k_mid] is not None and cd_frame[k_mid] is not None and abs(api_cd[k_mid] - cd_frame[k_mid]) < 1e-6, \
        f"frame CD {cd_frame[k_mid]} ≠ simulate_volumetric CD {api_cd[k_mid]} at mid-height"
    assert abs((api_cd[-1] or 0) - (cd_frame[-1] or 0)) < 1e-6, "bottom CD differs from simulate_volumetric"
    # the schematic etch: openings where the bottom slice cleared (the line straddling x = 0 is resist)
    openings = _intervals(final[-1], x)
    out.update(t_fine=t_fine, front_fine=front_fine, times=times, dev=dev, arrival=arr, cleared=cleared, i_space=i_space, cd_mid=api_cd[k_mid],
               cd_top=api_cd[0], cd_bottom=api_cd[-1], openings=openings, ls_status=ls.status)
    _PP_CACHE[key] = out
    return out


# ---------------------------------------------------------------------------
# Shared matplotlib storyboard: title, rail, header chips (README GIF + the APNG sequences)
# ---------------------------------------------------------------------------

FIG_W_IN, FIG_H_IN = S.ANIM_WIDTH_PX / S.LOGICAL_DPI, 4.5


def _frame(th: S.Theme, title: str, subtitle: str, rail: list[tuple[str, bool]], active: int, header: str,
           chips: tuple, schematic: bool):
    """A blank 800 × 450 frame with the title, the progress rail and the stage header + grade chips."""
    fig = plt.figure(figsize=(FIG_W_IN, FIG_H_IN))
    fig.text(0.03, 0.965, title, fontsize=S.TITLE_PT + 1, fontweight="semibold", color=th.ink, ha="left", va="top")
    fig.text(0.03, 0.905, subtitle, fontsize=S.SMALL_PT, color=th.ink2, ha="left", va="top")
    hx = fig.add_axes([0, 0, 1, 1], zorder=-1)
    hx.set_xlim(0, 1)
    hx.set_ylim(0, 1)
    hx.axis("off")
    # the rail
    xs = np.linspace(0.05, 0.95, len(rail))
    y = 0.815
    for i in range(len(rail) - 1):
        dashed = rail[i + 1][1]
        col = th.s(1) if i < active else th.axis
        hx.plot([xs[i], xs[i + 1]], [y, y], color=col, lw=1.6, ls=(0, (2.5, 2.5)) if dashed else "-", zorder=1,
                solid_capstyle="butt")
    for i, (label, sch) in enumerate(rail):
        done, cur = i < active, i == active
        face = th.s(1) if (done or cur) else th.surface
        edge = th.s(1) if (done or cur) else th.axis
        marker = "s" if sch else "o"
        if sch and (done or cur):
            face = th.surface
        hx.plot([xs[i]], [y], marker=marker, ms=10 if cur else 7, mfc=face, mec=edge, mew=1.6,
                ls=(0, (1, 1)) if sch else "-", zorder=3)
        hx.text(xs[i], y - 0.045, label, ha="center", va="top", fontsize=S.SMALL_PT - (0 if cur else 0.5),
                color=th.ink if cur else th.ink2, fontweight="semibold" if cur else "normal",
                style="italic" if sch else "normal")
    # the header and its chips
    t = hx.text(0.03, 0.70, header, fontsize=S.BASE_PT + 0.5, fontweight="semibold",
                color=th.ink, ha="left", va="center")
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    x = hx.transData.inverted().transform(t.get_window_extent(r))[1][0] + 0.015
    for label, slug in chips:
        txt = f"{tokens._mark(slug)} {label}" + (" · Planned" if slug == "planned" else "")
        ch = tokens.chip(hx, slug, (x, 0.70), th.name, label=txt)
        fig.canvas.draw()
        x = hx.transData.inverted().transform(ch.get_window_extent(r))[1][0] + 0.022
    if schematic:
        tokens.chip(hx, "planned", (x, 0.70), th.name, outlined=True, label="schematic — not modelled")
    return fig, hx


def _xz_axes(fig, rect, th, x, thickness, substrate=PP_SUBSTRATE_NM, labels=True):
    ax = fig.add_axes(rect)
    S.style_axes(ax, th, grid=None)
    dx = float(x[1] - x[0])
    ax.set_xlim(x[0] - dx / 2, x[-1] + dx / 2)
    ax.set_ylim(thickness + substrate, -8)
    ax.set_xlabel("x (nm)" if labels else "")
    ax.set_ylabel("depth (nm)" if labels else "")
    if not labels:
        ax.set_xticks([])
        ax.set_yticks([])
    return ax


def _substrate(ax, th, x0, x1, top, depth, *, trenches=(), trench_depth=0.0, schematic=False, label=True):
    sub = tokens.theme(th.name)["material"]["substrate"]
    edge = tokens.theme(th.name)["material_stroke"]["substrate"]
    ax.add_patch(Rectangle((x0, top), x1 - x0, depth, facecolor=sub, edgecolor="none", zorder=1))
    for a, b in trenches:  # schematic etched region: hatched, dashed outline
        ax.add_patch(Rectangle((a, top), b - a, trench_depth, facecolor=th.surface, edgecolor=th.ink2, lw=1.0,
                               ls=(0, (3, 2)), hatch="////", zorder=2))
    if label:
        ax.text(x1 - 6, top + depth - 8, "Si substrate" + (" (schematic below the resist)" if schematic else ""),
                ha="right", va="bottom", fontsize=S.SMALL_PT - 1, color=edge, zorder=3)


def _field(ax, field, x, z, cmap=None, vmax=None, zorder=1):
    dx, dz = float(x[1] - x[0]), float(z[1] - z[0])
    return ax.imshow(field, origin="upper", extent=[x[0] - dx / 2, x[-1] + dx / 2, z[-1] + dz / 2, z[0] - dz / 2],
                     aspect="auto", cmap=cmap or S.field_cmap(), vmin=0, vmax=vmax if vmax else float(np.max(field)),
                     interpolation="bilinear", zorder=zorder)


def _resist_region(ax, th, keep: np.ndarray, x, z, alpha=1.0, zorder=3):
    """Undeveloped resist (keep = True) drawn in the resist fill with its outline."""
    resist = tokens.theme(th.name)["material"]["resist"]
    edge = tokens.theme(th.name)["material_stroke"]["resist"]
    dx, dz = float(x[1] - x[0]), float(z[1] - z[0])
    ext = [x[0] - dx / 2, x[-1] + dx / 2, z[-1] + dz / 2, z[0] - dz / 2]
    m = np.ma.masked_where(~keep, np.ones_like(keep, dtype=float))
    ax.imshow(m, origin="upper", extent=ext, aspect="auto", cmap=ListedColormap([resist]), vmin=0, vmax=1,
              interpolation="nearest", alpha=alpha, zorder=zorder)
    if keep.any() and (~keep).any():
        ax.contour(x, z, keep.astype(float), levels=[0.5], colors=[edge], linewidths=S.HAIR_PT * 1.4, alpha=alpha,
                   zorder=zorder + 0.1)


def _note(ax, lines, th, y0=0.97, size=None):
    """Plain text lines in a frameless side panel."""
    ax.axis("off")
    for i, (txt, bold) in enumerate(lines):
        ax.text(0.0, y0 - i * 0.085, txt, transform=ax.transAxes, ha="left", va="top", color=th.ink if bold else th.ink2,
                fontsize=(size or S.SMALL_PT), fontweight="semibold" if bold else "normal")


# ---------------------------------------------------------------------------
# Flagship frames (README GIF) — one function per stage, sub-frame index ``k``
# ---------------------------------------------------------------------------

MAIN = [0.075, 0.105, 0.50, 0.505]
SIDE = [0.665, 0.105, 0.305, 0.505]
PP_TITLE = "From photon to pattern"
PP_SUB = ("150 nm lines, 300 nm pitch · F$_2$ 157.63 nm, NA 0.75, σ 0.7 · 150 nm resist on Si · 16 mJ/cm² · "
          "etch and strip schematic")
RAIL = [(s[1], s[4]) for s in STAGES]


def _pupil_panel(ax, d, th, orders_upto: int | None = None, labels: bool = True):
    pf = d["pupil"]
    ax.imshow(np.ma.masked_where(pf <= 0, pf), extent=[-1, 1, -1, 1], origin="lower",
              cmap=ListedColormap([tokens.theme(th.name)["pupil"]["fill"]]), vmin=0, vmax=1, zorder=2)
    ax.add_patch(Circle((0, 0), 1.0, fill=False, ec=th.ink2, lw=1.6, zorder=3))
    lim = 1 + d["sigma"]
    ax.add_patch(Circle((0, 0), lim, fill=False, ec=th.ink2, lw=0.9, ls=(0, (4, 3)), zorder=3))
    if orders_upto is not None:
        pcol = tokens.theme(th.name)["pupil"]
        for m, u, amp in d["orders"]:
            if abs(m) > orders_upto or amp < 1e-6:
                continue
            col = {0: pcol["order0"], 1: pcol["order1"]}.get(abs(m), pcol["order2"])
            ax.add_patch(Circle((u, 0), d["sigma"], fill=True, fc=col, alpha=0.18, ec=col, lw=1.2, zorder=4))
            ax.plot([u], [0], "o", ms=5, color=col, zorder=5)
            if labels:
                ax.text(u, 0.80 if m % 2 else -0.86, f"{'+' if m > 0 else ('−' if m < 0 else '')}{abs(m)}\n|c|={amp:.2f}",
                        ha="center", va="center", fontsize=S.SMALL_PT - 1.5, color=th.ink2, zorder=6)
    r = 1.85 if orders_upto else 1.15
    ax.set_xlim(-r, r)
    ax.set_ylim(-r * 0.62 if orders_upto else -r, r * 0.62 if orders_upto else r)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.text(0.0, -1.0 - 0.06, "pupil NA 0.75", ha="center", va="top", fontsize=S.SMALL_PT - 1, color=th.ink2, zorder=6)


def pp_stage_main(ax_fig, d, th, key, k, rect=MAIN, small=False):
    """Draw the main panel of stage ``key`` (sub-frame ``k``) into a new axes at ``rect``; returns the axes."""
    fig = ax_fig
    x, z, T = d["x"], d["z"], d["thickness"]
    if key == "pupil":
        ax = fig.add_axes(rect)
        _pupil_panel(ax, d, th)
        return ax
    if key == "mask":
        ax = fig.add_axes(rect)
        _pupil_panel(ax, d, th, orders_upto=(0, 1, 2)[min(k, 2)], labels=not small)
        return ax
    if key == "aerial":
        ax = fig.add_axes(rect)
        S.style_axes(ax, th, grid="y")
        xi, cut = d["x_img"], d["cuts"][k]
        for a, b in _intervals(d["mask_row"] < 0.5, xi):
            ax.axvspan(a, b, ymin=0.94, ymax=1.0, color=th.ink2, lw=0)
        ax.fill_between(xi, 0, cut, color=th.s(1), alpha=0.15, lw=0)
        ax.plot(xi, cut, color=th.s(1), lw=S.LINE_PT)
        if k:
            ax.plot(xi, d["cuts"][0], color=th.ink2, lw=S.HAIR_PT, ls=(0, (2, 2)))
        ax.set_xlim(xi[0], xi[-1])
        ax.set_ylim(0, 1.32)
        if not small:
            ax.set_xlabel("x (nm)")
            ax.set_ylabel("I / clear field")
            ax.text(0.02, 0.86, f"focus {PP_FOCUS[k]:+.0f} nm · contrast {d['contrast'][k]:.2f}", transform=ax.transAxes,
                    fontsize=S.BASE_PT, fontweight="semibold", color=th.ink)
            ax.text(0.98, 0.985, "mask lines", transform=ax.transAxes, ha="right", va="top", fontsize=S.SMALL_PT - 1.5,
                    color=th.surface)
        else:
            ax.set_xticks([])
            ax.set_yticks([])
        return ax
    ax = _xz_axes(fig, rect, th, x, T, labels=not small)
    _substrate(ax, th, x[0] - 3, x[-1] + 3, T, PP_SUBSTRATE_NM, label=not small)
    if key == "film":
        _field(ax, d["I_xz"], x, z)
    elif key == "latent":
        _field(ax, d["latent"], x, z, vmax=1.0)
    elif key == "bake":
        _field(ax, d["bakes"][k], x, z, vmax=1.0)
    elif key == "develop":
        _field(ax, d["bakes"][-1], x, z, vmax=1.0)
        dev = d["dev"][k]
        band = np.ma.masked_where(~dev, np.ones_like(dev, dtype=float))
        dx, dz = float(x[1] - x[0]), float(z[1] - z[0])
        ax.imshow(band, origin="upper", extent=[x[0] - dx / 2, x[-1] + dx / 2, z[-1] + dz / 2, z[0] - dz / 2],
                  aspect="auto", cmap=ListedColormap([tokens.theme(th.name)["material"]["water"]]), vmin=0, vmax=1,
                  interpolation="nearest", zorder=2)
        t = d["times"][k]
        if 0 < t and dev.any():
            ax.contour(x, z, d["arrival"], levels=[t], colors=[th.s(2)], linewidths=S.LINE_PT, zorder=3)
    elif key in ("etch", "strip"):
        final = d["dev"][-1]
        frac = (1 / 3, 2 / 3, 1.0)[min(k, 2)] if key == "etch" else 1.0
        _substrate(ax, th, x[0] - 3, x[-1] + 3, T, PP_SUBSTRATE_NM, trenches=d["openings"], trench_depth=PP_ETCH_NM * frac,
                   label=not small)
        if key == "etch" or k == 0:
            _resist_region(ax, th, ~final, x, z, alpha=1.0 if key == "etch" else 0.35)
        if not small:
            ax.text(0.5, 0.015, "SCHEMATIC — not modelled", transform=ax.transAxes, ha="center", va="bottom",
                    fontsize=S.BASE_PT, fontweight="semibold", color=th.ink2, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.3", fc=th.surface, ec=th.ink2, ls=(0, (3, 2)), lw=0.8))
    if key in ("film", "latent", "bake", "develop"):
        ax.axhline(T, color=th.axis, lw=S.HAIR_PT)
    return ax


def pp_stage_side(fig, d, th, key, k):
    x, z = d["x"], d["z"]
    if key == "pupil":
        ax = fig.add_axes(SIDE)
        _note(ax, [("What the engine samples", True),
                   (f"F$_2$ 157.63 nm, conventional σ {d['sigma']}", False),
                   (f"{d['n_source']} source points inside σ·NA", False),
                   ("one Hopkins/SOCS kernel set per focus", False),
                   ("", False), ("Dashed: the (1+σ)·NA/λ mask support", False)], th)
        return
    if key == "mask":
        ax = fig.add_axes(SIDE)
        S.style_axes(ax, th, grid=None)
        xm, row = d["x_img"], d["mask_row"]
        ax.fill_between(xm, 0, 1 - row, step="mid", color=th.ink2, lw=0)
        ax.set_xlim(xm[0], xm[-1])
        ax.set_ylim(0, 1.6)
        ax.set_yticks([])
        ax.set_xlabel("mask x (nm)")
        ax.set_title("150 nm opaque lines, 300 nm pitch", fontsize=S.SMALL_PT)
        u1 = d["orders"][4][1]
        ax.text(0.02, 0.95, f"order m sits at m·λ/(p·NA) = {u1:.2f}·m\n±1 inside the pupil, ±2 only partly", transform=ax.transAxes,
                va="top", fontsize=S.SMALL_PT - 1, color=th.ink2)
        return
    if key == "aerial":
        ax = fig.add_axes(SIDE)
        S.style_axes(ax, th, grid="both")
        ax.plot(d["curve_z"], d["curve"], color=th.s(1))
        S.dot(ax, [PP_FOCUS[k]], [d["contrast"][k]], th.s(1), th, zorder=5)
        ax.set_xlim(-400, 400)
        ax.set_ylim(0, 1.0)
        ax.set_xlabel("defocus (nm)")
        ax.set_ylabel("image contrast")
        ax.set_title("contrast through focus", fontsize=S.SMALL_PT)
        return
    if key == "film":
        ax = fig.add_axes(SIDE)
        S.style_axes(ax, th, grid="both")
        ax.plot(d["S"], d["zs"], color=th.s(2))
        ax.set_ylim(d["thickness"], 0)
        ax.set_xlim(0, float(d["S"].max()) * 1.25)
        ax.set_xlabel("S(z) = (n$_r$/n$_0$)|E(z)|²")
        ax.set_ylabel("depth (nm)")
        mx = d["maxima"]
        if len(mx) >= 2:
            xv = float(d["S"].max()) * 1.12
            ax.annotate("", xy=(xv, mx[0]), xytext=(xv, mx[1]), arrowprops=dict(arrowstyle="<->", color=th.ink2, lw=S.HAIR_PT))
            ax.text(xv * 0.97, (mx[0] + mx[1]) / 2, f"λ/2n = {d['period']:.1f} nm", rotation=90, ha="right", va="center",
                    fontsize=S.SMALL_PT - 1, color=th.ink2)
        ax.set_title(f"Si reflects R = {d['R']:.2f}: standing wave", fontsize=S.SMALL_PT)
        return
    if key in ("latent", "bake"):
        ax = fig.add_axes(SIDE)
        S.style_axes(ax, th, grid="both")
        i_s = d["i_space"]
        ax.plot(d["latent"][:, i_s], z, color=th.ink2, lw=S.HAIR_PT * 1.3, ls=(0, (2, 2)) if key == "bake" else "-")
        if key == "bake":
            ax.plot(d["bakes"][k][:, i_s], z, color=th.s(1))
            ax.text(0.04, 0.04, f"standing-wave amplitude ×{d['sw_amps'][k]:.2f}", transform=ax.transAxes,
                    fontsize=S.SMALL_PT, color=th.ink, fontweight="semibold")
            ax.set_title(f"space centre · σ = {PP_PEB_XY * np.sqrt(PP_BAKE_FRAC[k]):.0f}/{PP_PEB_Z * np.sqrt(PP_BAKE_FRAC[k]):.1f} nm", fontsize=S.SMALL_PT)
        else:
            ax.set_title("space centre: banded every λ/2n", fontsize=S.SMALL_PT)
        ax.set_ylim(d["thickness"], 0)
        ax.set_xlim(0, 1)
        ax.set_xlabel("exposed fraction 1 − m")
        ax.set_ylabel("depth (nm)")
        return
    if key == "develop":
        ax = fig.add_axes(SIDE)
        S.style_axes(ax, th, grid="both")
        sel = d["t_fine"] <= d["times"][k] + 1e-9
        ax.plot(d["t_fine"], d["front_fine"], color=th.axis, lw=S.HAIR_PT)
        ax.plot(d["t_fine"][sel], d["front_fine"][sel], color=th.s(2))
        S.dot(ax, [d["times"][k]], [d["cleared"][k]], th.s(2), th, zorder=5)
        ax.set_xlim(0, PP_T_DEV)
        ax.set_ylim(d["thickness"] * 1.05, 0)
        ax.set_xlabel("development time (s)")
        ax.set_ylabel("front depth in the space (nm)")
        ax.set_title(f"t = {d['times'][k]:.1f} s of {PP_T_DEV:.0f} s · developer fills the cleared resist", fontsize=S.SMALL_PT)
        if k == len(d["times"]) - 1:
            ax.text(0.04, 0.06, f"developed line CD {d['cd_mid']:.0f} nm mid-height,\n{d['cd_bottom']:.0f} nm at the substrate",
                    transform=ax.transAxes, fontsize=S.SMALL_PT - 0.5, color=th.ink, fontweight="semibold")
        return
    ax = fig.add_axes(SIDE)
    if key == "etch":
        _note(ax, [("Not simulated — an idealised transfer", True),
                   ("the engine's developed resist is the mask", False),
                   ("vertical walls through the openings", False),
                   ("no etch rate, selectivity, erosion,", False),
                   ("loading or bias; depth illustrative", False),
                   ("", False), ("Matrix: etch and pattern transfer, Planned", False)], th)
    else:
        w = [b - a for a, b in d["openings"]]
        _note(ax, [("Not simulated — resist removed", True),
                   (f"line pitch {PP_PITCH:.0f} nm in the substrate", False),
                   (f"line width = developed bottom CD {d['cd_bottom']:.0f} nm", False),
                   (f"(engine); trench {np.mean(w):.0f} nm wide", False),
                   ("an ideal transfer: real etch adds bias", False),
                   ("", False), ("Matrix: etch and pattern transfer, Planned", False)], th)


def pp_sequence(d):
    """[(stage index, sub-frame k, duration ms)] — the storyboard shared by the GIF and the SVG timeline."""
    seq = [(0, 0, 1800)]
    seq += [(1, k, 1100 if k < 2 else 1600) for k in range(3)]
    seq += [(2, k, 450 if k not in (0, len(PP_FOCUS) - 1) else 900) for k in range(len(PP_FOCUS))]
    seq += [(3, 0, 2200), (4, 0, 2000)]
    seq += [(5, k, 900 if k < 2 else 1600) for k in range(len(PP_BAKE_FRAC))]
    nd = len(d["times"])
    seq += [(6, k, 260 if k < nd - 1 else 1800) for k in range(nd)]
    seq += [(7, k, 600 if k < 2 else 1500) for k in range(3)]
    seq += [(8, k, 700 if k == 0 else 1500) for k in range(2)]
    return seq


def pp_summary_frame(d, th):
    """The designed still: all nine stages as a 3 × 3 contact sheet with their chips."""
    fig = plt.figure(figsize=(FIG_W_IN, FIG_H_IN))
    fig.text(0.03, 0.965, PP_TITLE + ": nine stages", fontsize=S.TITLE_PT + 1, fontweight="semibold", color=th.ink, va="top")
    fig.text(0.03, 0.905, PP_SUB, fontsize=S.SMALL_PT - 0.5, color=th.ink2, va="top")
    hx = fig.add_axes([0, 0, 1, 1], zorder=-1)
    hx.set_xlim(0, 1)
    hx.set_ylim(0, 1)
    hx.axis("off")
    last = {0: 0, 1: 2, 2: 0, 3: 0, 4: 0, 5: 2, 6: len(d["times"]) - 1, 7: 2, 8: 1}
    for i, (key, _rl, title, chips, sch) in enumerate(STAGES):
        r, c = divmod(i, 3)
        x0, y0 = 0.04 + c * 0.325, 0.60 - r * 0.285
        ax = pp_stage_main(fig, d, th, key, last[i], rect=[x0, y0, 0.28, 0.20], small=True)
        if key == "aerial":
            ax.set_ylim(0, 1.32)
        short = SHORT[i]
        hx.text(x0, y0 + 0.215, short, fontsize=S.SMALL_PT - 0.5, fontweight="semibold", color=th.ink, va="bottom")
        slug = chips[-1][1]
        tokens.chip(hx, slug, (x0 + 0.28, y0 + 0.228), th.name, word=True, ha="right",
                    label=("schematic" if sch else f"{tokens._mark(slug)} {tokens.GRADES[slug][1]}"),
                    outlined=sch)
    return fig


def pp_frames(d, th: S.Theme):
    plt.rcParams["figure.max_open_warning"] = 0
    frames = []
    for si, k, _ms in pp_sequence(d):
        key, _rl, title, chips, sch = STAGES[si]
        fig, _hx = _frame(th, PP_TITLE, PP_SUB, RAIL, si, title, chips, sch)
        pp_stage_main(fig, d, th, key, k)
        pp_stage_side(fig, d, th, key, k)
        frames.append(fig)
    frames.append(pp_summary_frame(d, th))
    return frames


def pp_durations(d) -> list[int]:
    return [ms for _si, _k, ms in pp_sequence(d)] + [4000]


# ---------------------------------------------------------------------------
# Flagship, site form: a two-layer animated SVG on the storyboard's timeline
# ---------------------------------------------------------------------------


def _png_uri(index_rows: np.ndarray, palette, transparent: tuple[int, ...] = ()) -> str:
    """An 8-bit indexed PNG data URI (optional tRNS: palette indices drawn fully transparent)."""
    import struct  # noqa: PLC0415
    import zlib  # noqa: PLC0415

    h, w = index_rows.shape

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + index_rows[i].astype(np.uint8).tobytes() for i in range(h))
    body = chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0)) + chunk(b"PLTE", b"".join(bytes(c) for c in palette))
    if transparent:
        body += chunk(b"tRNS", bytes(0 if i in transparent else 255 for i in range(len(palette))))
    data = b"\x89PNG\r\n\x1a\n" + body + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


PP_ALT = ("Animation in nine stages for 150 nm lines at 300 nm pitch: pupil fill, mask orders, aerial image through "
          "focus, standing waves in the resist, latent image, bake, a level-set front clearing the spaces to leave "
          "131 nm lines, then a labelled schematic etch and strip.")


def _simplify(points: list, eps: float) -> list:
    """Ramer–Douglas–Peucker: drop the vertices of a polyline that lie within ``eps`` px of the simplified line
    (headroom under the 120 KB animated-SVG cap; invisible at the drawn stroke widths)."""
    if len(points) < 3:
        return list(points)
    p = np.asarray(points, dtype=float)
    keep = np.zeros(len(p), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = p[i], p[j]
        ab = b - a
        n = float(np.hypot(*ab))
        seg = p[i + 1:j] - a
        dist = np.abs(ab[0] * seg[:, 1] - ab[1] * seg[:, 0]) / n if n > 0 else np.hypot(seg[:, 0], seg[:, 1])
        k = int(np.argmax(dist))
        if dist[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return [tuple(points[i]) for i in np.nonzero(keep)[0]]


#: Chip font size passed to svgkit.chip: its text is 0.9 × this, ≥ 10 px at the 688 px column (≥ 13.9 units of 960).
CHIP_SIZE = 15.6


def _compact(svg: str) -> str:
    """Byte headroom under the animated-SVG cap without changing a pixel: drop attributes that state the default
    (font-weight 400, rx 0, a stroke width on an unstroked shape) and hoist the round caps and joins, which almost
    every stroke uses, onto the root as inherited presentation attributes (elements that set another value keep it)."""
    svg = svg.replace(' font-weight="400"', "").replace(' rx="0"', "")
    svg = re.sub(r' stroke="none" stroke-width="[0-9.]+"', ' stroke="none"', svg)
    svg = svg.replace(' stroke-linecap="round"', "").replace(' stroke-linejoin="round"', "")
    return svg.replace("<svg ", '<svg stroke-linecap="round" stroke-linejoin="round" ', 1)


def pp_svg(d, theme: S.Theme) -> str:
    import svgkit as K  # noqa: PLC0415

    Wd, Hd = 960, 540
    s = K.Svg(Wd, Hd, theme.name, PP_TITLE, PP_ALT, generator="docs/figures/sim/fig_process_anim.py (photon-to-pattern-anim)")
    t = tokens.theme(theme.name)
    x, z, T = d["x"], d["z"], d["thickness"]
    dx, dz = float(x[1] - x[0]), float(z[1] - z[0])
    xmin, xmax = float(x[0] - dx / 2), float(x[-1] + dx / 2)
    MX, MY, MW, MH = 78, 206, 520, 262            # main panel
    SX, SY, SW, SH = 664, 206, 266, 262           # side panel
    ZTOP, ZBOT = -8.0, T + PP_SUBSTRATE_NM

    def X(v):
        return MX + (v - xmin) / (xmax - xmin) * MW

    def Z(v):
        return MY + (v - ZTOP) / (ZBOT - ZTOP) * MH

    ramp = K.field_ramp(256)

    def field_uri(a, vmax):
        return _png_uri((np.clip(a / vmax, 0, 1) * 255).round().astype(np.uint8), ramp)

    def mask_uri(m, colour):
        return _png_uri(m.astype(np.uint8), [(0, 0, 0), _hex_rgb(colour)], transparent=(0,))

    # defs: every raster once, placed with <use> (the still reuses them)
    img_h = Z(z[-1] + dz / 2) - Z(0.0)
    imgs = {"film": field_uri(d["I_xz"], float(d["I_xz"].max())), "latent": field_uri(d["latent"], 1.0)}
    for k, b in enumerate(d["bakes"]):
        imgs[f"bake{k}"] = field_uri(b, 1.0)
    for k, m in enumerate(d["dev"]):
        if m.any():
            imgs[f"dev{k}"] = mask_uri(m, t["material"]["water"])
    imgs["resist"] = mask_uri(~d["dev"][-1], t["material"]["resist"])
    for name, uri in imgs.items():
        s.defs.append(f'<image id="pp-{name}" x="0" y="0" width="{K.fmt(MW)}" height="{K.fmt(img_h)}" '
                      f'preserveAspectRatio="none" href="{uri}"/>')
    hatch = s.hatch("pp-hatch", s.c("ink2"), spacing=6, sw=1.0)

    def use(name, x0=MX, y0=None, scale=1.0, opacity=None, cls=None):
        y0 = Z(0.0) if y0 is None else y0
        op = f' opacity="{K.fmt(opacity)}"' if opacity is not None else ""
        c = f' class="{cls}"' if cls else ""
        tr = f"translate({K.fmt(x0)},{K.fmt(y0)})" + (f" scale({K.fmt(scale)})" if scale != 1.0 else "")
        s.add(f'<use href="#pp-{name}" transform="{tr}"{op}{c}/>')

    def pts(xs, ys, step=1):
        out = []
        for a, b in list(zip(xs, ys))[::step]:
            q = (int(round(float(a))), int(round(float(b))))
            if not out or q != out[-1]:
                out.append(q)
        return _simplify(out, 0.6)

    def contour_lines(field, level):
        from contourpy import contour_generator  # noqa: PLC0415

        return contour_generator(x, z, field).lines(level)

    # --- title (shared by both layers)
    s.text(32, 36, PP_TITLE, size=20, anchor="start", weight=600)
    s.text(32, 60, "150 nm lines, 300 nm pitch · F₂ 157.63 nm, NA 0.75, σ 0.7 · 150 nm resist on Si · 16 mJ/cm² · "
           "engine output; etch and strip schematic", size=K.SMALL, anchor="start", color="ink2")

    # --- timeline
    seq = pp_sequence(d)
    SUMMARY_S = 0.0  # the GIF closes on the contact sheet; the SVG rests on the strip (its still is the sheet)
    starts, tcur = [], 0.0
    for _si, _k, ms in seq:
        starts.append(tcur)
        tcur += ms / 1000.0
    T_ANIM = tcur + SUMMARY_S
    anim = K.Anim(s, loops=3)
    FADE = 0.12

    def window(cls, t0, t1):
        kf = anim.keyframes(cls, T_ANIM)
        kf.at(0, "opacity:0")
        if t0 > 0:
            kf.at(max(t0 - FADE, 0.0), "opacity:0")
        kf.at(t0, "opacity:1").at(t1, "opacity:1")
        if t1 < T_ANIM - 1e-9:
            kf.at(min(t1 + FADE, T_ANIM), "opacity:0").at(T_ANIM, "opacity:0")
        anim.animate(f".{cls}", cls, T_ANIM)

    stage_t = {}
    for i, (si, k, ms) in enumerate(seq):
        a, b = stage_t.get(si, (starts[i], starts[i]))
        stage_t[si] = (min(a, starts[i]), starts[i] + ms / 1000.0)
    sub_t = {(si, k): (starts[i], starts[i] + ms / 1000.0) for i, (si, k, ms) in enumerate(seq)}

    rail_x = np.linspace(60, 900, len(STAGES))
    RY = 98

    def xz_frame():
        for xv in (-300, -200, -100, 0, 100, 200, 300):
            s.line(X(xv), MY + MH, X(xv), MY + MH + 5, "axis", 1.0)
            s.text(X(xv), MY + MH + 20, f"{xv:d}".replace("-", "−"), size=K.SMALL, color="ink2")
        s.text(MX + MW / 2, MY + MH + 40, "x (nm)", size=K.SMALL, color="ink2")
        for zv in (0, 50, 100, 150, 200, 250):
            s.line(MX - 5, Z(zv), MX, Z(zv), "axis", 1.0)
            s.text(MX - 9, Z(zv) + 4.5, str(zv), size=K.SMALL, anchor="end", color="ink2")
        s.text(26, MY + MH / 2, "depth (nm)", size=K.SMALL, color="ink2", rotate=-90)

    def substrate(trench=0.0):
        s.rect(MX, Z(T), MW, Z(ZBOT) - Z(T), fill=t["material"]["substrate"], stroke="none")
        if trench > 0:
            for a, b in d["openings"]:
                s.rect(X(a), Z(T), X(b) - X(a), Z(T + trench) - Z(T), fill="surface", stroke="none")
                s.rect(X(a), Z(T), X(b) - X(a), Z(T + trench) - Z(T), fill=hatch, stroke="ink2", sw=1.2, dash="5 3")
        s.text(MX + MW - 8, Z(ZBOT) - 8, "Si substrate", size=K.SMALL, anchor="end", color=t["material_stroke"]["substrate"])

    def side_axes(xlabel, ylabel, xt, yt, title=None):
        s.rect(SX, SY, SW, SH, fill="none", stroke="axis", sw=1.0)
        for xv, xs_ in xt:
            s.line(xs_, SY + SH, xs_, SY + SH + 5, "axis", 1.0)
            s.text(xs_, SY + SH + 20, xv, size=K.SMALL, color="ink2")
        for yv, ys_ in yt:
            s.line(SX - 5, ys_, SX, ys_, "axis", 1.0)
            s.text(SX - 8, ys_ + 4.5, yv, size=K.SMALL, anchor="end", color="ink2")
        s.text(SX + SW / 2, SY + SH + 40, xlabel, size=K.SMALL, color="ink2")
        if ylabel:
            s.text(SX - 38, SY + SH / 2, ylabel, size=K.SMALL, color="ink2", rotate=-90)
        if title:
            s.text(SX, SY - 10, title, size=K.SMALL, anchor="start", color="ink2")

    def note(lines, y0=SY + 14):
        for i, (txt, bold) in enumerate(lines):
            s.text(SX - 14, y0 + i * 22, txt, size=K.SMALL if not bold else K.LABEL, anchor="start",
                   color="ink" if bold else "ink2", weight=600 if bold else 400)

    def header(si):
        _key, _rl, title, chips, sch = STAGES[si]
        s.text(32, 168, title, size=16, anchor="start", weight=600)
        cx = 32 + K.text_width(title, 16, 600) + 10
        for label, slug in chips:
            lab = f"{label}" + (" · Planned" if slug == "planned" else "")
            cx += K.chip(s, cx, 163, slug, size=CHIP_SIZE, label=lab) + 8
        if sch:
            K.chip(s, cx, 163, "planned", size=CHIP_SIZE, outlined=True, label="schematic — not modelled")

    def rail_node(i, on, cur):
        sch = STAGES[i][4]
        r = 8 if cur else 6
        fill = "surface" if (sch or not on) else "blue"
        stroke = "blue" if on else "axis"
        if sch:
            s.rect(rail_x[i] - r, RY - r, 2 * r, 2 * r, fill=fill, stroke=stroke, sw=1.8, dash="3 2", rx=2)
        else:
            s.circle(rail_x[i], RY, r, fill=fill, stroke=stroke, sw=1.8)

    def rail(active):
        for i in range(active):
            s.line(rail_x[i], RY, rail_x[i + 1], RY, "blue", 2.0, dash="4 4" if STAGES[i + 1][4] else None)
        for i in range(active + 1):
            rail_node(i, True, i == active)
            cur = i == active
            sch = STAGES[i][4]
            if cur:
                s.text(rail_x[i], RY + 26, STAGES[i][1], size=K.SMALL + 0.5, color="ink", weight=600, italic=sch, halo=4)

    def pupil_main(upto=None, cx=MX + MW / 2, cy=MY + MH / 2, r=None, labels=True):
        r = r or (MH * 0.36 if upto is None else MH * 0.30)
        # the engine's pupil fill is a disc: its radius (in pupil units) read from the sampled array
        pf = d["pupil"]
        n = pf.shape[0]
        rad = float(np.sqrt((pf > 0).sum() / np.pi)) / ((n - 1) / 2)
        s.circle(cx, cy, r * (1 + d["sigma"]), stroke="ink2", sw=1.0, dash="5 4")
        if upto is not None:
            pc = t["pupil"]
            for m, u, amp in d["orders"]:
                if abs(m) > upto or amp < 1e-6:
                    continue
                col = {0: pc["order0"], 1: pc["order1"]}.get(abs(m), pc["order2"])
                s.circle(cx + u * r, cy, rad * r, fill=tokens.mix(col, t["surface"], 0.78), stroke=col, sw=1.2, opacity=0.9)
        s.circle(cx, cy, rad * r, fill=t["pupil"]["fill"], stroke=t["pupil_stroke"]["fill"], sw=1.0)
        if upto is not None:
            pc = t["pupil"]
            for m, u, amp in d["orders"]:
                if abs(m) > upto or amp < 1e-6:
                    continue
                col = {0: pc["order0"], 1: pc["order1"]}.get(abs(m), pc["order2"])
                s.circle(cx + u * r, cy, 4.5, fill=col, stroke="surface", sw=1.2)
                if labels:
                    sign = "+" if m > 0 else ("−" if m < 0 else "")
                    s.text(cx + u * r, cy - r - 8 if m == 0 else cy + r + 20 + 16 * (abs(m) - 1),
                           f"{sign}{abs(m)}  |c| = {amp:.2f}", size=K.SMALL, color="ink2", halo=True)
        s.circle(cx, cy, r, stroke="ink2", sw=1.8)
        if labels:
            s.text(cx, cy + r * (1 + d["sigma"]) + 2 if upto is None else MY + MH + 22,
                   "pupil NA 0.75 · dashed: (1+σ)·NA/λ support", size=K.SMALL, color="ink2")

    with anim.layer("anim"):
        for i in range(len(STAGES) - 1):
            s.line(rail_x[i], RY, rail_x[i + 1], RY, "axis", 2.0, dash="4 4" if STAGES[i + 1][4] else None)
        for i, st in enumerate(STAGES):
            rail_node(i, False, False)
            s.text(rail_x[i], RY + 26, st[1], size=K.SMALL, color="ink2", italic=st[4])
        window("gxz", stage_t[3][0], stage_t[8][1])
        with s.group("gxz"):
            xz_frame()
        for si, (key, _rl, _title, _chips, sch) in enumerate(STAGES):
            cls = f"g{si}"
            t0, t1 = stage_t[si]
            window(cls, t0, t1)
            with s.group(cls):
                rail(si)
                header(si)
                ks = sorted(k for (a, k) in sub_t if a == si)

                def sub(k):
                    c = f"g{si}k{k}"
                    if len(ks) > 1:
                        window(c, *sub_t[(si, k)])
                    return c

                if key == "pupil":
                    pupil_main()
                    note([("What the engine samples", True), (f"F₂ 157.63 nm, conventional σ {d['sigma']}", False),
                          (f"{d['n_source']} source points inside σ·NA", False),
                          ("Hopkins / SOCS kernels per focus plane", False)])
                elif key == "mask":
                    pupil_main(upto=0)
                    r_p = MH * 0.30
                    cxp, cyp = MX + MW / 2, MY + MH / 2
                    pf = d["pupil"]
                    rad = float(np.sqrt((pf > 0).sum() / np.pi)) / ((pf.shape[0] - 1) / 2)
                    pc = t["pupil"]
                    for k in ks[1:]:  # each new order pair stays until the stage ends
                        c = f"g{si}k{k}"
                        window(c, sub_t[(si, k)][0], stage_t[si][1])
                        with s.group(c):
                            for m, u, amp in d["orders"]:
                                if abs(m) != k or amp < 1e-6:
                                    continue
                                col = {1: pc["order1"]}.get(abs(m), pc["order2"])
                                s.circle(cxp + u * r_p, cyp, rad * r_p, fill=col, stroke=col, sw=1.2, opacity=0.28)
                                s.circle(cxp + u * r_p, cyp, 4.5, fill=col, stroke="surface", sw=1.2)
                                s.text(cxp + u * r_p, cyp + r_p + 20 + 16 * (abs(m) - 1),
                                       f"{'+' if m > 0 else '−'}{abs(m)}  |c| = {amp:.2f}", size=K.SMALL, color="ink2")
                    xm, row = d["x_img"], d["mask_row"]
                    xs_ = lambda v: SX + (v - xm[0]) / (xm[-1] - xm[0]) * SW  # noqa: E731
                    s.text(SX - 14, SY + 14, "the mask: 150 nm opaque lines", size=K.LABEL, anchor="start", weight=600)
                    for a, b in _intervals(row < 0.5, xm):
                        s.rect(xs_(max(a, xm[0])), SY + 50, xs_(min(b, xm[-1])) - xs_(max(a, xm[0])), 40, mat="absorber", sw=0.8)
                    s.line(SX, SY + 90, SX + SW, SY + 90, "axis", 1.0)
                    u1 = d["orders"][4][1]
                    note([(f"order m sits at m·λ/(p·NA) = {u1:.2f}·m", False), ("±1 pass the pupil whole;", False),
                          ("±2 only through its far rim", False), ("|c| from the exact mask spectrum", False)], y0=SY + 124)
                elif key == "aerial":
                    xi = d["x_img"]
                    XI = lambda v: MX + (v - xi[0]) / (xi[-1] - xi[0]) * MW  # noqa: E731
                    YI = lambda v: MY + MH - v / 1.32 * MH  # noqa: E731
                    s.rect(MX, MY, MW, MH, fill="none", stroke="axis", sw=1.0)
                    for a, b in _intervals(d["mask_row"] < 0.5, xi):
                        s.rect(XI(max(a, xi[0])), MY, XI(min(b, xi[-1])) - XI(max(a, xi[0])), 10, mat="absorber", sw=0)
                    for yv in (0.0, 0.5, 1.0):
                        s.line(MX - 5, YI(yv), MX, YI(yv), "axis", 1.0)
                        s.text(MX - 9, YI(yv) + 4.5, f"{yv:.1f}", size=K.SMALL, anchor="end", color="ink2")
                    s.text(26, MY + MH / 2, "I / clear field", size=K.SMALL, color="ink2", rotate=-90)
                    for xv in (-200, 0, 200):
                        s.line(XI(xv), MY + MH, XI(xv), MY + MH + 5, "axis", 1.0)
                        s.text(XI(xv), MY + MH + 20, f"{xv:d}".replace("-", "−"), size=K.SMALL, color="ink2")
                    s.text(MX + MW / 2, MY + MH + 40, "x (nm)", size=K.SMALL, color="ink2")
                    s.polyline(pts([XI(v) for v in xi], [YI(v) for v in d["cuts"][0]], 2), "ink2", 1.0, dash="3 3")
                    zc, cc = d["curve_z"], d["curve"]
                    ZX = lambda v: SX + (v + 400) / 800 * SW  # noqa: E731
                    CY = lambda v: SY + SH - v * SH  # noqa: E731
                    side_axes("defocus (nm)", "image contrast", [("−400", ZX(-400)), ("0", ZX(0)), ("400", ZX(400))],
                              [("0", CY(0)), ("0.5", CY(0.5)), ("1", CY(1))], "contrast through focus")
                    s.polyline(pts([ZX(v) for v in zc], [CY(v) for v in cc]), "blue", 2.0)
                    for k in ks:
                        with s.group(sub(k)):
                            s.polyline(pts([XI(v) for v in xi], [YI(v) for v in d["cuts"][k]], 2), "blue", 2.4)
                            s.text(MX + 12, MY + 34, f"focus {PP_FOCUS[k]:+.0f} nm · contrast {d['contrast'][k]:.2f}",
                                   size=K.BASE, anchor="start", weight=600, halo=True)
                            s.circle(ZX(PP_FOCUS[k]), CY(d["contrast"][k]), 5, fill="blue", stroke="surface", sw=1.5)
                else:
                    if key in ("film", "latent", "bake", "develop"):
                        substrate()
                    if key == "film":
                        use("film")
                        Sm = float(d["S"].max()) * 1.25
                        SXf = lambda v: SX + v / Sm * SW  # noqa: E731
                        SZ = lambda v: SY + v / T * SH  # noqa: E731
                        side_axes("S(z) = (nᵣ/n₀)|E(z)|²", "depth (nm)", [("0", SXf(0)), ("1", SXf(1.0))],
                                  [("0", SZ(0)), ("50", SZ(50)), ("100", SZ(100)), ("150", SZ(150))],
                                  f"silicon reflects R = {d['R']:.2f}")
                        s.polyline(pts([SXf(v) for v in d["S"]], [SZ(v) for v in d["zs"]], 3), "orange", 2.0)
                        mx = d["maxima"]
                        if len(mx) >= 2:
                            xa = SXf(float(d["S"].max()) * 1.1)
                            s.line(xa, SZ(mx[0]), xa, SZ(mx[1]), "ink2", 1.2)
                            s.line(xa - 4, SZ(mx[0]), xa + 4, SZ(mx[0]), "ink2", 1.2)
                            s.line(xa - 4, SZ(mx[1]), xa + 4, SZ(mx[1]), "ink2", 1.2)
                            s.text(xa - 6, SZ((mx[0] + mx[1]) / 2) + 4, f"λ/2n = {d['period']:.1f} nm", size=K.SMALL,
                                   anchor="end", color="ink", halo=True)
                    elif key in ("latent", "bake"):
                        i_s = d["i_space"]
                        PX = lambda v: SX + v * SW  # noqa: E731
                        PZ = lambda v: SY + v / T * SH  # noqa: E731
                        side_axes("exposed fraction 1 − m", "depth (nm)", [("0", PX(0)), ("0.5", PX(0.5)), ("1", PX(1))],
                                  [("0", PZ(0)), ("50", PZ(50)), ("100", PZ(100)), ("150", PZ(150))],
                                  "space centre (x = 150 nm)")
                        s.polyline(pts([PX(v) for v in d["latent"][:, i_s]], [PZ(v) for v in z]), "ink2",
                                   1.4 if key == "bake" else 2.0, dash="3 3" if key == "bake" else None)
                        if key == "latent":
                            use("latent")
                        else:
                            for k in ks:
                                with s.group(sub(k)):
                                    use(f"bake{k}")
                                    s.polyline(pts([PX(v) for v in d["bakes"][k][:, i_s]], [PZ(v) for v in z]), "blue", 2.2)
                                    f = PP_BAKE_FRAC[k]
                                    s.text(SX + 8, SY + SH - 30, f"bake σ {PP_PEB_XY * np.sqrt(f):.0f} / {PP_PEB_Z * np.sqrt(f):.1f} nm",
                                           size=K.SMALL, anchor="start", color="ink2", halo=True)
                                    s.text(SX + 8, SY + SH - 12, f"standing wave ×{d['sw_amps'][k]:.2f}", size=K.SMALL,
                                           anchor="start", weight=600, halo=True)
                    elif key == "develop":
                        use("bake2")
                        TX = lambda v: SX + v / PP_T_DEV * SW  # noqa: E731
                        TZ = lambda v: SY + v / (T * 1.05) * SH  # noqa: E731
                        side_axes("development time (s)", "front depth in the space (nm)",
                                  [("0", TX(0)), ("15", TX(15)), ("30", TX(30))],
                                  [("0", TZ(0)), ("50", TZ(50)), ("100", TZ(100)), ("150", TZ(150))],
                                  "developer fills the cleared resist")
                        s.polyline(pts([TX(v) for v in d["t_fine"]], [TZ(v) for v in d["front_fine"]]), "axis", 1.2)
                        for k in ks:
                            with s.group(sub(k)):
                                if f"dev{k}" in imgs:
                                    use(f"dev{k}")
                                tk = float(d["times"][k])
                                if tk > 0:
                                    for ln in contour_lines(d["arrival"], tk):
                                        s.polyline(pts([X(a) for a in ln[:, 0]], [Z(b) for b in ln[:, 1]], 2), "orange", 2.0)
                                sel = d["t_fine"] <= tk + 1e-9
                                s.polyline(pts([TX(v) for v in d["t_fine"][sel]], [TZ(v) for v in d["front_fine"][sel]]),
                                           "orange", 2.2)
                                s.circle(TX(tk), TZ(d["cleared"][k]), 5, fill="orange", stroke="surface", sw=1.5)
                                s.text(SX + SW - 8, SY + 18, f"t = {tk:.1f} s", size=K.BASE, anchor="end", weight=600, halo=True)
                                if k == ks[-1]:
                                    s.text(SX + 8, SY + SH - 30, f"developed line {d['cd_mid']:.0f} nm mid-height,",
                                           size=K.SMALL, anchor="start", weight=600, halo=True)
                                    s.text(SX + 8, SY + SH - 12, f"{d['cd_bottom']:.0f} nm at the substrate (engine)",
                                           size=K.SMALL, anchor="start", weight=600, halo=True)
                    elif key in ("etch", "strip"):
                        for k in ks:
                            with s.group(sub(k)):
                                frac = (1 / 3, 2 / 3, 1.0)[k] if key == "etch" else 1.0
                                substrate(trench=PP_ETCH_NM * frac)
                                if key == "etch" or k == 0:
                                    use("resist", opacity=1.0 if key == "etch" else 0.35)
                        s.label_box(MX + MW / 2, MY + MH - 14, "SCHEMATIC — not modelled", size=K.BASE, color="ink",
                                    fill="surface", stroke="ink2", weight=600)
                        if key == "etch":
                            note([("Not simulated: an idealised transfer", True), ("the engine's developed resist is the mask;", False),
                                  ("vertical walls through its openings;", False), ("no etch rate, selectivity, erosion,", False),
                                  ("loading or bias; depth illustrative", False), ("", False),
                                  ("matrix: etch and pattern transfer, Planned", False)])
                        else:
                            w = float(np.mean([b - a for a, b in d["openings"]]))
                            note([("Not simulated: resist removed", True), (f"lines at {PP_PITCH:.0f} nm pitch in the substrate,", False),
                                  (f"{d['cd_bottom']:.0f} nm wide = the engine's developed", False),
                                  (f"bottom CD; trenches {w:.0f} nm", False), ("a real etch adds bias and slope", False),
                                  ("", False), ("matrix: etch and pattern transfer, Planned", False)])
    with anim.layer("still"):
        _pp_svg_summary(s, d, theme, use, X, Z, MX, MW, img_h, hatch)
    anim.install()
    return _compact(s.render())


def _pp_svg_summary(s, d, theme, use, X, Z, MX, MW, img_h, hatch):
    """Nine thumbnails with their chips: the closing frame and the reduced-motion still."""
    import svgkit as K  # noqa: PLC0415

    t = tokens.theme(theme.name)
    T = d["thickness"]
    TW, TH = 272, 104
    sc = TW / MW
    for i, (key, _rl, _title, chips, sch) in enumerate(STAGES):
        r, c = divmod(i, 3)
        x0, y0 = 40 + c * 300, 112 + r * 140
        s.text(x0, y0 - 10, SHORT[i], size=K.LABEL, anchor="start", weight=600)
        slug = chips[-1][1]
        if sch:
            K.chip(s, x0 + TW, y0 - 14, "planned", size=CHIP_SIZE, outlined=True, label="schematic", anchor="end")
        else:
            K.chip(s, x0 + TW, y0 - 14, slug, size=CHIP_SIZE, anchor="end")
        if key in ("pupil", "mask"):
            pf = d["pupil"]
            rad = float(np.sqrt((pf > 0).sum() / np.pi)) / ((pf.shape[0] - 1) / 2)
            cx, cy, rr = x0 + TW / 2, y0 + TH / 2, 30
            if key == "mask":
                pc = t["pupil"]
                for m, u, amp in d["orders"]:
                    if abs(m) > 2 or amp < 1e-6:
                        continue
                    col = {0: pc["order0"], 1: pc["order1"]}.get(abs(m), pc["order2"])
                    s.circle(cx + u * rr, cy, rad * rr, fill=col, stroke=col, sw=1.0, opacity=0.3)
            s.circle(cx, cy, rad * rr, fill=t["pupil"]["fill"], stroke=t["pupil_stroke"]["fill"], sw=1.0)
            s.circle(cx, cy, rr, stroke="ink2", sw=1.6)
            continue
        if key == "aerial":
            xi = d["x_img"]
            s.rect(x0, y0, TW, TH, fill="none", stroke="axis", sw=1.0)
            p = _simplify([(int(round(x0 + (v - xi[0]) / (xi[-1] - xi[0]) * TW)), int(round(y0 + TH - c_ / 1.32 * TH)))
                           for v, c_ in zip(xi, d["cuts"][0])], 0.6)
            s.polyline(p, "blue", 2.0)
            continue
        # x–z thumbnails: the main panel scaled into the tile
        ztop = Z(0.0)
        zb = Z(T + 70)

        def tx(v):
            return x0 + (v - MX) * sc

        def ty(v):
            return y0 + (v - ztop) * sc

        sub_top = ty(Z(T))
        s.rect(x0, sub_top, TW, y0 + TH - sub_top, fill=t["material"]["substrate"], stroke="none")
        name = {"film": "film", "latent": "latent", "bake": "bake2", "develop": "bake2"}.get(key)
        if name:
            use(name, x0=x0, y0=y0, scale=sc)
        if key == "develop":
            use(f"dev{len(d['dev']) - 1}", x0=x0, y0=y0, scale=sc)
        if key in ("etch", "strip"):
            for a, b in d["openings"]:
                s.rect(tx(X(a)), sub_top, (X(b) - X(a)) * sc, min((Z(T + PP_ETCH_NM) - Z(T)) * sc, y0 + TH - sub_top - 6),
                       fill=hatch, stroke="ink2",
                       sw=1.0, dash="4 3")
            if key == "etch":
                use("resist", x0=x0, y0=y0, scale=sc)
        _ = zb
        s.rect(x0, y0, TW, TH, fill="none", stroke="axis", sw=1.0)


PP_CAPTION = (
    "<strong>From photon to pattern, one exposure in nine stages.</strong> 150 nm lines on a 300 nm "
    "pitch, F<sub>2</sub> 157.63 nm, NA 0.75, σ 0.7, 150 nm of the default (illustrative) resist on Si "
    "at 16 mJ/cm²: the pupil fill, the mask's orders, the aerial image through ±300 nm of focus, "
    "standing waves every λ/2n = 47.8 nm, the Dill latent image, a 20/10 nm bake that damps the bands to "
    "×0.43 (closed form ×0.42) and a level-set front that leaves 131 nm lines. Etch and strip are a "
    "schematic, an idealised vertical transfer of the developed profile, not computed. <em>Model: "
    "Illumination pupil fills ✅ · Exact thin-mask spectrum ✅ · Hopkins imaging ✅ · Defocus / "
    "through-focus imaging ✅ · Thin-film transfer matrix ✅ · volumetric exposure 🔶 (separable "
    "I<sub>aer</sub>·S(z)) · post-exposure bake ✅ · 3D development (level set) ✅ (🔶 first-order front) · "
    "Etch and pattern transfer 🗺️ (schematic only).</em>")

register(FigureSpec(
    name="photon-to-pattern-anim",
    group="anim",
    compute=pp_compute,
    draw=pp_svg,
    alt=PP_ALT,
    caption=PP_CAPTION,
    pages=("pipeline.md", "README.md"),
    subdir="anim",
    fmt="svg",
    extra={"readme_fmt": "gif", "readme_frames": pp_frames,
           "readme_duration_ms": pp_durations,
           "model_rows": {"Hopkins imaging": "Hopkins imaging (factorized TCC/SOCS)",
                          "volumetric exposure": "Volumetric (z-resolved) exposure",
                          "post-exposure bake": "Post-exposure bake (anisotropic Gaussian)"}},
))


# ---------------------------------------------------------------------------
# LIGA: a filtered bending-magnet exposure accumulating, threshold development, schematic electroforming
# ---------------------------------------------------------------------------

LG_CD_UM, LG_PITCH_UM, LG_T_UM = 100.0, 200.0, 500.0
LG_FILTER = [("Al", 20.0)]
LG_FRACS = (0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.0)
LG_PLATE_UM = (120.0, 260.0, 400.0)   # schematic electroform heights (illustrative)
LG_STAGES = (
    ("dose", "depth dose", "(a) The filtered white beam deposits dose through 500 µm of PMMA",
     (("LIGA depth dose and exposure time", "implemented"),), False),
    ("expose", "exposure", "(b) Exposure accumulates over the scan",
     (("LIGA depth dose and exposure time", "implemented"), ("proximity diffraction", "implemented")), False),
    ("develop", "develop", "(c) Development: dose above the clearing dose dissolves",
     (("LIGA depth dose and exposure time", "implemented"),), False),
    ("plate", "electroform*", "(d) Electroforming — schematic, not modelled", (("deposition", "planned"),), True),
    ("strip", "strip*", "(e) Strip — schematic, not modelled", (("resist strip", "planned"),), True),
)


def liga_seq_compute(fast: bool):
    huv = native()
    import highuvlith.api as api  # noqa: PLC0415

    n = 64 if fast else 128
    bm = huv.SourceConfig.synchrotron_liga_bending_magnet()
    r = api.simulate_liga(source=bm, source_distance_m=15.0, vertical_scan_mm=50.0, resist_thickness_um=LG_T_UM,
                          filters=LG_FILTER, cd_nm=LG_CD_UM * 1e3, pitch_nm=LG_PITCH_UM * 1e3, grid_size=n,
                          pixel_nm=2 * LG_PITCH_UM * 1e3 / n, nz=32 if fast else 64, warn=False)
    vol = np.asarray(r.volume.values)
    mid = vol.shape[1] // 2
    D = vol[:, mid, :].copy()                       # absolute dose after the full exposure (kJ/cm³)
    x = np.asarray(r.volume.x_nm) / 1e3
    z = np.asarray(r.volume.z_nm) / 1e3
    dz = float(z[1] - z[0])
    zd, Dd = (np.asarray(a, dtype=float).copy() for a in r.depth_dose)
    th = float(r.bottom_dose_kj_cm3)                 # the clearing (threshold) dose the engine develops at
    T = float(r.exposure_time_s)

    def depth(Dxz):                                  # develop_depth's rule: dissolved from the top while D ≥ threshold
        below = Dxz < th
        first = np.where(below.any(axis=0), below.argmax(axis=0), Dxz.shape[0])
        return first * dz

    depths = [depth(D * f) for f in LG_FRACS]
    eng_depth = np.asarray(r.developed_depth.values)[mid] / 1e3
    assert np.allclose(depths[-1], eng_depth, atol=1e-6), "threshold depth at t = T differs from the engine's developed_depth"
    assert all(np.all(a <= b + 1e-9) for a, b in zip(depths, depths[1:])), "developable depth not monotone in exposure time"
    assert float(depths[-1].max()) >= LG_T_UM - dz, "the open columns do not clear to the substrate at t = T"
    assert abs(T - 996) < 20 and r.top_dose_kj_cm3 < 20.0 and not r.exceeds_damage_ceiling, (T, r.top_dose_kj_cm3)
    assert abs(Dd[-1] - th) < 1e-6 * th, "the bottom dose is the clearing dose by construction"
    i_open = int(np.argmin(np.abs(x - LG_PITCH_UM / 2)))
    return {"x": x, "z": z, "D": D, "zd": zd, "Dd": Dd, "th": th, "T": T, "depths": depths, "top": r.top_dose_kj_cm3,
            "ceiling": 20.0, "ratio": r.dose_ratio, "E": (r.mean_energy_top_kev, r.mean_energy_bottom_kev),
            "i_open": i_open, "status": r.status}


LG_TITLE = "LIGA: exposure to developed PMMA"
LG_SUB = ("2.5 GeV bending magnet, 15 m, 50 mm scan, 20 µm Al filter · 100 µm lines, 200 µm pitch · 500 µm PMMA · "
          "electroforming schematic")


def _lg_xz(fig, rect, d, th, labels=True):
    ax = fig.add_axes(rect)
    S.style_axes(ax, th, grid=None)
    x, z = d["x"], d["z"]
    dx = float(x[1] - x[0])
    ax.set_xlim(x[0] - dx / 2, x[-1] + dx / 2)
    ax.set_ylim(LG_T_UM + 90, -15)
    sub = tokens.theme(th.name)["material"]["substrate"]
    ax.add_patch(Rectangle((x[0] - dx, LG_T_UM), x[-1] - x[0] + 2 * dx, 90, facecolor=sub, edgecolor="none", zorder=1))
    if labels:
        ax.set_xlabel("x (µm)")
        ax.set_ylabel("depth (µm)")
    else:
        ax.set_xticks([])
        ax.set_yticks([])
    return ax


def _lg_absorbers(ax, d, th):
    x = d["x"]
    for c in (-LG_PITCH_UM, 0.0, LG_PITCH_UM):     # Au absorbers of the 1:1 mask (lines centred on x = 0)
        a, b = max(c - LG_CD_UM / 2, x[0]), min(c + LG_CD_UM / 2, x[-1])
        if b > a:
            ax.add_patch(Rectangle((a, -14), b - a, 10, facecolor=tokens.theme(th.name)["material"]["absorber"],
                                   edgecolor="none", zorder=4, clip_on=False))


def liga_seq_frames(d, th: S.Theme):
    plt.rcParams["figure.max_open_warning"] = 0
    rail = [(s[1], s[4]) for s in LG_STAGES]
    x, z = d["x"], d["z"]
    dz = float(z[1] - z[0])
    frames, durs = [], []

    def frame(si):
        key, _rl, title, chips, sch = LG_STAGES[si]
        return _frame(th, LG_TITLE, LG_SUB, rail, si, title, chips, sch)

    # (a) depth dose
    fig, _ = frame(0)
    ax = fig.add_axes([0.09, 0.12, 0.52, 0.49])
    S.style_axes(ax, th, grid="both")
    ax.semilogx(d["Dd"], d["zd"], color=th.s(1))
    ax.axvline(d["th"], color=th.s(2), lw=S.HAIR_PT * 1.4, ls=(0, (3, 2)))
    ax.axvline(d["ceiling"], color=th.ink2, lw=S.HAIR_PT * 1.4, ls=(0, (1, 2)))
    ax.text(d["th"] * 1.06, 40, f"clearing dose {d['th']:.0f} kJ/cm³", color=th.s(2), fontsize=S.SMALL_PT - 0.5, va="top")
    ax.text(d["ceiling"] * 0.94, 40, "damage ceiling 20", color=th.ink2, fontsize=S.SMALL_PT - 0.5, ha="right", va="top")
    ax.set_ylim(LG_T_UM, 0)
    ax.set_xlim(1.5, 30)
    ax.set_xlabel("absorbed dose at the end of exposure (kJ/cm³, log)")
    ax.set_ylabel("depth in PMMA (µm)")
    side = fig.add_axes([0.68, 0.12, 0.29, 0.49])
    _note(side, [("Absolute, from ring and scan", True), (f"exposure time {d['T']:.0f} s", False),
                 (f"top {d['top']:.1f} kJ/cm³ · ratio {d['ratio']:.2f}", False),
                 (f"mean photon {d['E'][0]:.1f} → {d['E'][1]:.1f} keV", False), ("(the beam hardens with depth)", False)], th)
    frames.append(fig)
    durs.append(2600)
    # (b) exposure accumulating
    vmax = float(d["D"].max())
    for k, f in enumerate(LG_FRACS):
        fig, _ = frame(1)
        ax = _lg_xz(fig, [0.09, 0.12, 0.52, 0.49], d, th)
        _field(ax, d["D"] * f, x, z, vmax=vmax)
        _lg_absorbers(ax, d, th)
        ax.contour(x, z, d["D"] * f, levels=[d["th"]], colors=[th.s(2)], linewidths=S.LINE_PT, zorder=3)
        ax.text(0.02, 0.03, f"t = {f * d['T']:.0f} s of {d['T']:.0f} s", transform=ax.transAxes, color="#ffffff",
                fontsize=S.BASE_PT, fontweight="semibold", zorder=5)
        side = fig.add_axes([0.70, 0.12, 0.27, 0.49])
        S.style_axes(side, th, grid="both")
        side.semilogx(d["Dd"], d["zd"], color=th.axis, lw=S.HAIR_PT)
        side.semilogx(d["Dd"] * f, d["zd"], color=th.s(1))
        side.axvline(d["th"], color=th.s(2), lw=S.HAIR_PT * 1.4, ls=(0, (3, 2)))
        side.set_ylim(LG_T_UM, 0)
        side.set_xlim(0.2, 12)
        side.set_xlabel("dose in the opening (kJ/cm³)")
        side.set_ylabel("depth (µm)")
        side.set_title(f"dissolvable to {d['depths'][k][d['i_open']]:.0f} µm", fontsize=S.SMALL_PT)
        frames.append(fig)
        durs.append(500 if f < 1 else 1600)
    # (c) development (threshold): the engine's developed depth map
    fig, _ = frame(2)
    ax = _lg_xz(fig, [0.09, 0.12, 0.52, 0.49], d, th)
    keep = z[:, None] >= d["depths"][-1][None, :]
    _resist_region(ax, th, keep, x, z)
    _lg_absorbers(ax, d, th)
    side = fig.add_axes([0.68, 0.12, 0.29, 0.49])
    _note(side, [("Threshold development", True), (f"PMMA dissolves where D ≥ {d['th']:.0f} kJ/cm³", False),
                 ("the engine's developed depth map;", False), ("no development kinetics (the Python", False),
                 ("API exposes no PMMA rate model)", False), ("edges pixel-averaged at 3 µm here", False)], th)
    frames.append(fig)
    durs.append(2400)
    # (d) schematic electroforming, (e) strip
    metal = tokens.theme(th.name)["material"]["metal"]
    opens = _intervals(d["depths"][-1] >= LG_T_UM - dz, x)
    for si, hts in ((3, LG_PLATE_UM), (4, (None, LG_PLATE_UM[-1]))):
        for k, h in enumerate(hts):
            fig, _ = frame(si)
            ax = _lg_xz(fig, [0.09, 0.12, 0.52, 0.49], d, th)
            if si == 3 or h is None:
                _resist_region(ax, th, keep, x, z, alpha=1.0 if si == 3 else 0.35)
            hh = LG_PLATE_UM[-1] if h is None else h
            for a, b in opens:
                ax.add_patch(Rectangle((a, LG_T_UM - hh), b - a, hh, facecolor=metal, edgecolor=th.ink2, lw=1.0,
                                       ls=(0, (3, 2)), hatch="..", zorder=4))
            ax.text(0.5, 0.015, "SCHEMATIC — not modelled", transform=ax.transAxes, ha="center", va="bottom",
                    fontsize=S.BASE_PT, fontweight="semibold", color=th.ink2, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.3", fc=th.surface, ec=th.ink2, ls=(0, (3, 2)), lw=0.8))
            side = fig.add_axes([0.68, 0.12, 0.29, 0.49])
            if si == 3:
                _note(side, [("Not simulated: idealised plating", True), ("metal fills the developed openings", False),
                             ("from the conductive substrate;", False), ("no current density, voids or stress;", False),
                             ("height illustrative", False), ("", False), ("matrix: etch and pattern transfer", False),
                             ("(deposition), Planned", False)], th)
            else:
                _note(side, [("Not simulated: PMMA removed", True), ("metal microstructures remain:", False),
                             (f"{LG_PITCH_UM - LG_CD_UM:.0f} µm wide, {LG_PLATE_UM[-1]:.0f} µm tall here;", False),
                             ("usable as a moulding insert", False), ("", False), ("matrix: etch and pattern transfer", False),
                             ("(deposition, strip), Planned", False)], th)
            frames.append(fig)
            durs.append(700 if (si == 3 and k < 2) or (si == 4 and k == 0) else 2200)
    d["_durs"] = durs
    return frames


def liga_seq_durations(d):
    return [2600] + [500] * (len(LG_FRACS) - 1) + [1600, 2400, 700, 700, 2200, 700, 2200]


register(FigureSpec(
    name="liga-exposure-sequence",
    group="anim",
    compute=liga_seq_compute,
    draw=liga_seq_frames,
    alt="Animation of a LIGA exposure of 500 micrometre PMMA through 100 micrometre lines: the filtered depth dose, the "
        "dose building up over the 996 s scan as the clearing-dose contour descends to the substrate, the developed "
        "openings, then a labelled schematic electroforming and strip.",
    caption="<strong>LIGA from exposure to developed PMMA: the clearing-dose contour descends to the "
            "substrate.</strong> A 2.5 GeV / 1.5 T bending magnet at 15 m with a 50 mm scan, a 20 µm Al "
            "filter and 20 µm Au absorbers: (a) the depth dose (top 8.6 kJ/cm³, under the 20 kJ/cm³ "
            "ceiling; 996 s to put 3 kJ/cm³ at the bottom of 500 µm); (b) the engine's absolute dose "
            "scaled by t/T as the scan proceeds; (c) the threshold-developed depth (a threshold, not "
            "development kinetics). Electroforming and strip (d, e) are a schematic, not computed. "
            "<em>Model: LIGA / deep X-ray depth dose and exposure time ✅ · LIGA proximity diffraction ✅ "
            "(🔶 thin-screen absorber; pixel-averaged here) · Etch and pattern transfer 🗺️ "
            "(electroforming and strip schematic).</em>",
    pages=("processes/liga-deep-xray.md",),
    subdir="anim",
    fmt="apng",
    still_frame=len(LG_FRACS) + 1,
    extra={"duration_ms": [2600] + [500] * (len(LG_FRACS) - 1) + [1600, 2400, 700, 700, 2200, 700, 2200]},
))


# ---------------------------------------------------------------------------
# LELE: two engine exposures, threshold printing, schematic etches into a hard mask and the substrate
# ---------------------------------------------------------------------------

LE_CD, LE_PITCH, LE_NA, LE_SIGMA = 38.0, 76.0, 0.93, 0.8
LE_OVERLAY = 3.0
LE_HM, LE_RES, LE_SUB, LE_ETCH = 14.0, 40.0, 50.0, 30.0   # schematic stack heights (nm, illustrative)
LE_STAGES = (
    ("exp1", "expose 1", "(a) Exposure 1: every other line, 152 nm pitch", (("Hopkins imaging", "implemented"), ("multiple patterning", "simplified")), False),
    ("dev1", "develop 1", "(b) Develop 1: constant-threshold resist", (("multiple patterning", "simplified"),), False),
    ("etch1", "etch 1*", "(c) Etch 1 into the hard mask — schematic", (("etch and pattern transfer", "planned"),), True),
    ("exp2", "expose 2", f"(d) Exposure 2: shifted one pitch (+{LE_OVERLAY:.0f} nm overlay error)", (("Hopkins imaging", "implemented"), ("multiple patterning", "simplified")), False),
    ("dev2", "develop 2", "(e) Develop 2: the printed union", (("multiple patterning", "simplified"),), False),
    ("etch2", "etch 2*", "(f) Etch 2 through both masks — schematic", (("etch and pattern transfer", "planned"),), True),
)


def lele_seq_compute(fast: bool):
    huv = native()
    src = huv.SourceConfig.arf_laser(LE_SIGMA)
    opt = huv.OpticsConfig(numerical_aperture=LE_NA)
    grid = huv.GridConfig(256, 1.1875)               # 304 nm: two double pitches
    res = huv.simulate_lele(src, opt, grid, LE_CD, LE_PITCH, overlay_x_nm=LE_OVERLAY)
    x = np.asarray(res.x_nm, dtype=float).copy()
    a1 = np.asarray(res.aerial1)
    a2 = np.asarray(res.aerial2_overlay)
    row = a1.shape[0] // 2
    d1, d2 = res.doses_mj_cm2
    I1, I2 = d1 * a1[row], d2 * a2[row]

    def mean_width(eth):
        ls = res.lines(eth)
        return float(np.mean([b - a for a, b in ls])) if ls else 0.0

    lo, hi = float(min(I1.min(), I2.min())), float(max(I1.max(), I2.max()))
    for _ in range(60):                               # dose-to-size: printed lines 38 nm wide
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if mean_width(mid) < LE_CD else (lo, mid)
    eth = (lo + hi) / 2
    p1, p2 = I1 < eth, I2 < eth                       # each exposure developed on its own (the engine's rule)
    union = np.asarray(res.printed_pattern(eth))[row].astype(bool)
    assert np.array_equal(union, p1 | p2), "per-exposure thresholds do not reproduce the engine's printed union"
    lines = res.lines(eth)
    widths = [b - a for a, b in lines]
    centres = sorted((a + b) / 2 for a, b in lines)
    pitches = np.diff(centres)
    assert len(lines) >= 3 and max(abs(w - LE_CD) for w in widths) < 0.5, f"line widths {widths}"
    walk = float(pitches.max() - pitches.min())
    assert abs(walk - 2 * LE_OVERLAY) < 0.2, f"pitch walk {walk:.2f} nm ≠ 2 × overlay"
    return {"x": x, "I1": I1 / d1, "I2": I2 / d2, "eth": eth / d1, "p1": p1, "p2": p2, "union": union, "lines": lines,
            "widths": widths, "pitches": pitches, "walk": walk, "c_combined": res.combined_contrast,
            "status": res.status}


LE_TITLE = "LELE: litho-etch-litho-etch"
LE_SUBTITLE = (f"38 nm lines at 76 nm pitch from two 152 nm-pitch exposures · ArF 193.4 nm, NA 0.93, σ 0.8 · "
          f"{LE_OVERLAY:.0f} nm overlay error · etches schematic")


def lele_seq_frames(d, th: S.Theme):
    plt.rcParams["figure.max_open_warning"] = 0
    rail = [(s[1], s[4]) for s in LE_STAGES]
    x = d["x"]
    dx = float(x[1] - x[0])
    mt = tokens.theme(th.name)
    frames = []

    def frame(si):
        key, _rl, title, chips, sch = LE_STAGES[si]
        return _frame(th, LE_TITLE, LE_SUBTITLE, rail, si, title, chips, sch)

    def stack(fig, resist=None, hm=None, trench=None, resist_blanket=False, schematic=False, resist_alpha=1.0):
        ax = fig.add_axes([0.08, 0.10, 0.89, 0.28])
        S.style_axes(ax, th, grid=None)
        ax.set_xlim(x[0] - dx / 2, x[-1] + dx / 2)
        top = LE_SUB + LE_HM + LE_RES
        ax.set_ylim(0, top + 4)
        ax.set_yticks([])
        ax.set_xlabel("x (nm)")
        ax.add_patch(Rectangle((x[0] - dx, 0), x[-1] - x[0] + 2 * dx, LE_SUB, facecolor=mt["material"]["substrate"], ec="none"))
        for a, b in (trench or []):
            ax.add_patch(Rectangle((a, LE_SUB - LE_ETCH), b - a, LE_ETCH, facecolor=th.surface, edgecolor=th.ink2,
                                   lw=1.0, ls=(0, (3, 2)), hatch="////", zorder=2))
        for a, b in (hm or []):
            ax.add_patch(Rectangle((a, LE_SUB), b - a, LE_HM, facecolor=mt["material"]["spacer"],
                                   edgecolor=mt["material_stroke"]["spacer"], lw=0.8, zorder=3))
        if resist_blanket:
            ax.add_patch(Rectangle((x[0] - dx, LE_SUB + LE_HM), x[-1] - x[0] + 2 * dx, LE_RES,
                                   facecolor=mt["material"]["resist"], ec="none", alpha=0.85, zorder=3))
        for a, b in (resist or []):
            ax.add_patch(Rectangle((a, LE_SUB + LE_HM), b - a, LE_RES, facecolor=mt["material"]["resist"],
                                   edgecolor=mt["material_stroke"]["resist"], lw=0.8, alpha=resist_alpha, zorder=3))
        ax.text(x[-1], LE_SUB / 2, "substrate", ha="right", va="center", fontsize=S.SMALL_PT - 1,
                color=mt["material_stroke"]["substrate"], zorder=4)
        if schematic:
            ax.text(0.5, 0.97, "SCHEMATIC — not modelled", transform=ax.transAxes, ha="center", va="top",
                    fontsize=S.SMALL_PT, fontweight="semibold", color=th.ink2, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.25", fc=th.surface, ec=th.ink2, ls=(0, (3, 2)), lw=0.8))
        return ax

    def image(fig, curves, eth, title):
        ax = fig.add_axes([0.08, 0.455, 0.89, 0.15])
        S.style_axes(ax, th, grid="y")
        for c, col, lw in curves:
            ax.plot(x, c, color=col, lw=lw)
        if eth is not None:
            ax.axhline(eth, color=th.ink2, lw=S.HAIR_PT, ls=(0, (3, 2)))
            ax.text(x[-1], eth, " threshold", va="bottom", ha="right", fontsize=S.SMALL_PT - 1.5, color=th.ink2)
        ax.set_xlim(x[0] - dx / 2, x[-1] + dx / 2)
        ax.set_ylim(0, None)
        ax.set_xticklabels([])
        ax.set_ylabel("I / clear", fontsize=S.SMALL_PT - 1)
        ax.set_title(title, fontsize=S.SMALL_PT, loc="left")
        return ax

    r1, r2 = _intervals(d["p1"], x), _intervals(d["p2"], x)
    seq = []
    seq.append((0, lambda f: (image(f, [(d["I1"], th.s(1), S.LINE_PT)], d["eth"], "aerial image of mask 1 (engine)"),
                              stack(f, resist_blanket=True)), 2000))
    seq.append((1, lambda f: (image(f, [(d["I1"], th.s(1), S.LINE_PT)], d["eth"], "lines remain where dose·I < threshold"),
                              stack(f, resist=r1)), 2000))
    seq.append((2, lambda f: (image(f, [(d["I1"], th.axis, S.HAIR_PT)], None, "hard mask opened in the spaces"),
                              stack(f, resist=r1, hm=r1, schematic=True)), 1400))
    seq.append((2, lambda f: (image(f, [(d["I1"], th.axis, S.HAIR_PT)], None, "resist 1 stripped"),
                              stack(f, hm=r1, schematic=True)), 1400))
    seq.append((3, lambda f: (image(f, [(d["I1"], th.axis, S.HAIR_PT), (d["I2"], th.s(2), S.LINE_PT)], d["eth"],
                                    "aerial image of mask 2, one pitch over, shifted by the overlay error (engine)"),
                              stack(f, hm=r1, resist_blanket=True)), 2000))
    seq.append((4, lambda f: (image(f, [(d["I2"], th.s(2), S.LINE_PT)], d["eth"], "resist 2 lines between the hard-mask lines"),
                              stack(f, hm=r1, resist=r2)), 2000))
    seq.append((5, lambda f: (image(f, [(d["I1"], th.axis, S.HAIR_PT), (d["I2"], th.axis, S.HAIR_PT)], None,
                                    "both masks protect: transfer of the union into the substrate"),
                              stack(f, hm=r1, resist=r2, trench=_intervals(~d["union"], x), schematic=True)), 1500))
    seq.append((5, lambda f: (image(f, [(d["I1"], th.axis, S.HAIR_PT), (d["I2"], th.axis, S.HAIR_PT)], None,
                                    "masks removed: lines at 76 nm pitch"),
                              stack(f, trench=_intervals(~d["union"], x), schematic=True)), 3200))
    for si, draw, _ms in seq:
        fig, _ = frame(si)
        draw(fig)
        if si == 5 and _ms > 3000:
            p = d["pitches"]
            fig.text(0.97, 0.405, f"engine union: line widths {np.mean(d['widths']):.1f} nm · pitches "
                     f"{p.min():.1f} / {p.max():.1f} nm · walk {d['walk']:.1f} nm = 2 × overlay", ha="right", va="center",
                     fontsize=S.SMALL_PT - 0.5, color=th.ink)
        frames.append(fig)
    return frames


register(FigureSpec(
    name="lele-sequence",
    group="anim",
    compute=lele_seq_compute,
    draw=lele_seq_frames,
    alt="Animation of litho-etch-litho-etch for 38 nm lines at 76 nm pitch, dry ArF: exposure 1 and its printed resist "
        "lines, a schematic hard-mask etch, exposure 2 one pitch over with a 3 nm overlay error, and a schematic etch "
        "of the union whose pitch alternates 73 and 79 nm.",
    caption="<strong>Two exposures one pitch apart print the split lines; a 3 nm overlay error walks the "
            "pitch, not the widths.</strong> 38 nm lines at 76 nm pitch (k<sub>1</sub> = 0.18, "
            "unprintable in one dry ArF exposure) as two 152 nm-pitch exposures (ArF, NA 0.93, σ 0.8), "
            "each engine aerial image printed by a constant threshold; the printed union alternates 73 "
            "and 79 nm. The hard-mask etch, the strips and the final etch are a schematic, not computed. "
            "<em>Model: Hopkins imaging ✅ · multiple patterning 🔶 (two engine exposures, "
            "constant-threshold resist) · Etch and pattern transfer 🗺️ (schematic only).</em>",
    pages=("research-modules.md",),
    subdir="anim",
    fmt="apng",
    still_frame=7,
    extra={"duration_ms": [2000, 2000, 1400, 1400, 2000, 2000, 1500, 3200],
           "model_rows": {"Hopkins imaging": "Hopkins imaging (factorized TCC/SOCS)",
                          "multiple patterning": "Multiple patterning (LELE, SADP, SAQP)"}},
))
