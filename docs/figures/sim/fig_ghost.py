"""Heralded ghost lithography figures (group ``ghost``): the entanglement witness, the Poisson and the counted
exposure, the dose noise against the address blur, and the current ladder of the two assumed writers.

Every number drawn here comes from ``highuvlith`` (``PairSource``, ``HeraldedWriter``, ``epr_witness``,
``noise_variance_ratio``, ``shot_noise_edge_sigma_nm``, ``simulate_counted_exposure``,
``simulate_ghost_lithography``) and is asserted in ``compute()`` against the numbers the pages print, so
``make_all.py --verify --group ghost`` checks the figures without drawing them. The few published values
that the API does not store (the error bars of the journal widths, the preprint widths, the multi-beam
writer's current) are named constants below with their source.

Honesty rules of the capability (🧪): no heralded electron writer exists and nothing has been written with
heralded electrons; the experiment (Preimesberger et al., Nature Physics 2026) demonstrated entanglement and
ghost IMAGING. Every writer shown is an assumed design point, and every sampled panel is one seeded run.
"""

from __future__ import annotations

import math

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

import style as S
from common import FigureSpec, native, register

GROUP = "ghost"
MODEL = "Heralded ghost lithography (electron–photon pairs) 🧪"
ELECTRON_CHARGE_C = 1.602176634e-19
#: 300 mm wafer area in cm² (π·15²), as ghost.rs' WAFER_300MM_AREA_CM2.
WAFER_CM2 = math.pi * 15.0 ** 2
SECONDS_PER_YEAR = 3.15576e7

#: Preimesberger et al., Nat. Phys. (2026), doi:10.1038/s41567-026-03506-x: the journal widths' 1σ errors
#: (the widths themselves come from PairSource.tu_wien_2026()).
JOURNAL_ERR_NM, JOURNAL_ERR_PER_UM = 44.0, 0.009
#: The same article's preprint, arXiv:2504.13163 (April 2025): widths whose product is 0.502 ± 0.047.
PREPRINT_NM, PREPRINT_PER_UM = 1448.0, 0.489
#: The preprint's reported variance product (its widths are rounded; their product, 0.5014, is within rounding of it).
PREPRINT_REPORTED = 0.502
#: The alternatives page's [17]: a multi-beam mask writer delivers a total of up to 1 µA (published, not modelled).
MULTI_BEAM_A = 1e-6


def _huv():
    native()  # the helpful error when the extension is missing
    import highuvlith  # noqa: PLC0415 — simulate_ghost_lithography is the api.py wrapper the page documents

    return highuvlith


def _dq(writer, **kw) -> dict[str, float]:
    return {name: value for name, value, *_ in writer.derived_quantities(**kw)}


def _model(qualifier: str) -> str:
    return f"<em>Model: {MODEL} ({qualifier}).</em>"


# ---------------------------------------------------------------------------
# 1. The entanglement witness plane
# ---------------------------------------------------------------------------


def _rejected(huv, src, dx: float, dk: float) -> bool:
    """Whether PairSource refuses these widths for ``src``'s optics (it enforces the two uncertainty floors)."""
    try:
        huv.PairSource(src.electron_energy_kev, src.beam_current_pa, src.photon_wavelength_nm, src.pair_probability,
                       position_correlation_nm=dx, momentum_correlation_per_um=dk,
                       illuminated_radius_um=src.illuminated_radius_um, collection_na=src.collection_na)
    except ValueError:
        return True
    return False


def _edge(reject) -> float:
    """The smallest accepted value of a monotone validation (bisection in log space)."""
    lo, hi = 1e-6, 1e6           # rejected, accepted
    assert reject(lo) and not reject(hi), "PairSource validation does not bracket a floor"
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if reject(mid) else (lo, mid)
    return hi


def _position_bound_nm(src, dk_per_um) -> np.ndarray:
    """The rigorous floor Δx₋ ≥ 1/(2k_max + Δk₊), k_max = 2π·NA/λ (ghost.rs position_correlation_bound_nm, which has
    no Python binding; witness_compute asserts it against PairSource's validation)."""
    return 1.0 / (4.0 * math.pi * src.collection_na / src.photon_wavelength_nm + np.asarray(dk_per_um) * 1e-3)


def witness_compute(fast: bool):
    huv = native()
    exp = huv.PairSource.tu_wien_2026()
    journal = exp.witness()
    preprint = huv.epr_witness(PREPRINT_NM, PREPRINT_PER_UM)
    airy = huv.PairSource.membrane(
        electron_energy_kev=exp.electron_energy_kev, beam_current_pa=exp.beam_current_pa,
        photon_wavelength_nm=exp.photon_wavelength_nm, collection_na=exp.collection_na,
        divergence_urad=exp.divergence_urad(), illuminated_radius_um=exp.illuminated_radius_um,
        pair_probability=exp.pair_probability)
    design = huv.PairSource.membrane_design_point()
    dk_axis = np.geomspace(0.03, 4.0, 120)
    dx_curve = _position_bound_nm(exp, dk_axis)
    dk_floor = _edge(lambda v: _rejected(huv, exp, 1e5, v))
    dx_at_exp = float(_position_bound_nm(exp, exp.momentum_correlation_per_um))
    dx_zero = float(_position_bound_nm(exp, 0.0))           # the Δk₊ → 0 value λ/(4π·NA)
    design_dx = float(_position_bound_nm(design, design.momentum_correlation_per_um))
    # --- physical asserts ---
    assert abs(journal["variance_product"] - 0.3213) < 1e-3 and journal["entangled"], journal
    assert not journal["steering"], "1164 nm × 0.487 /µm is above Reid's ½"
    assert abs(preprint["variance_product"] - 0.5014) < 1e-3 and preprint["entangled"], preprint
    # The rounded widths (±0.5 nm, ±0.0005 µm⁻¹) reproduce the reported product to within their rounding.
    assert abs(preprint["variance_product"] - PREPRINT_REPORTED) < 2e-3, preprint
    aw = airy.witness()
    assert abs(aw["position_correlation_nm"] - 707.0) < 1.0 and abs(aw["momentum_correlation_per_um"] - 0.487) < 1e-9, aw
    pw = design.witness()
    assert abs(pw["position_correlation_nm"] - 207.0) < 0.5 and abs(pw["momentum_correlation_per_um"] - 0.501) < 1e-3, pw
    # the closed-form floor is the one PairSource enforces, at several Δk₊ for the experiment and at the design point
    for src, dk in ((exp, 0.1), (exp, exp.momentum_correlation_per_um), (exp, 2.0),
                    (design, design.momentum_correlation_per_um)):
        got = _edge(lambda v: _rejected(huv, src, v, dk))
        assert abs(got / float(_position_bound_nm(src, dk)) - 1) < 1e-6, (src, dk, got)
    assert abs(dk_floor * exp.illuminated_radius_um - 1) < 1e-6, dk_floor
    assert abs(dx_at_exp - 228.8) < 0.1 and abs(dx_zero - 257.4) < 0.1, (dx_at_exp, dx_zero)
    return {"journal": journal, "preprint": preprint, "airy": aw, "design": pw,
            "dk_axis": dk_axis, "dx_curve": dx_curve, "dx_at_exp": dx_at_exp, "dx_zero": dx_zero,
            "dk_floor": dk_floor, "design_dx": design_dx,
            "na": exp.collection_na, "wavelength": exp.photon_wavelength_nm, "radius": exp.illuminated_radius_um,
            "design_na": design.collection_na}


DX = r"$\Delta x_-$"
DK = r"$\Delta k_+$"


def _along(ax, x: float, y_of, text: str, th: S.Theme, *, above: bool, colour: str, gap_px: float = 4.0):
    """A label set parallel to a line y_of(x) on log axes (angle from display space; call after layout)."""
    p0 = ax.transData.transform((x / 1.15, y_of(x / 1.15)))
    p1 = ax.transData.transform((x * 1.15, y_of(x * 1.15)))
    ang = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
    nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
    s = gap_px if above else -gap_px
    ax.annotate(text, (x, y_of(x)), xytext=(s * nx * 72 / S.LOGICAL_DPI, s * ny * 72 / S.LOGICAL_DPI),
                textcoords="offset points", rotation=ang, rotation_mode="anchor", ha="center",
                va="bottom" if above else "top", color=colour, fontsize=S.SMALL_PT)


def witness_draw(d, th: S.Theme):
    fig, ax = plt.subplots(figsize=(S.FULL_WIDTH, 5.4))
    S.style_axes(ax, th, grid="both")
    ax.set_xscale("log")
    ax.set_yscale("log")
    x0, x1, y0, y1 = 50.0, 4000.0, 0.05, 3.0
    xs = np.geomspace(x0, x1, 200)
    sep = 1e3 / xs          # Δx₋·Δk₊ = 1 (Δx in nm, Δk in rad/µm)
    reid = 0.5e3 / xs
    # entangled side (below the separable boundary), then the forbidden regions on top
    ax.fill_between(xs, y0, sep, color=th.s(1), alpha=0.08, linewidth=0, zorder=0.5)
    hatch_kw = dict(facecolor=th.band, edgecolor=th.axis, hatch="////", linewidth=0, zorder=0.8)
    ax.fill_betweenx(d["dk_axis"], x0, d["dx_curve"], **hatch_kw)
    ax.plot(d["dx_curve"], d["dk_axis"], color=th.ink2, linewidth=S.HAIR_PT * 1.2, zorder=0.9)
    ax.add_patch(Rectangle((x0, y0), x1 - x0, d["dk_floor"] - y0, **hatch_kw))
    ax.plot(xs, sep, color=th.ink, linewidth=S.LINE_PT, zorder=2)
    ax.plot(xs, reid, color=th.ink2, linewidth=S.HAIR_PT * 1.3, linestyle=(0, (4, 3)), zorder=2)
    box = dict(boxstyle="square,pad=0.2", facecolor=th.surface, edgecolor="none", alpha=0.88)
    ax.text(x0 * 1.07, y0 * 1.08, f"{DX} < 1/(2$k_{{max}}$ + {DK})\n$k_{{max}}$ = 2π·NA/λ, NA {d['na']:.2f}, "
            f"{d['wavelength']:.0f} nm\n{d['dx_at_exp']:.0f} nm at the measured {DK},\n"
            f"{d['dx_zero']:.0f} nm as {DK} $\\to$ 0",
            color=th.ink2, fontsize=S.SMALL_PT, ha="left", va="bottom", bbox=box, zorder=6, linespacing=1.35)
    ax.text(x1 / 1.05, d["dk_floor"] / 1.09, f"{DK} < 1/R = {d['dk_floor']:.3f} rad/µm (R = {d['radius']:.1f} µm)",
            color=th.ink2, fontsize=S.SMALL_PT, ha="right", va="top", bbox=box, zorder=6)
    ax.text(330, 0.115, "entangled side: below the solid line", color=th.ink2, fontsize=S.SMALL_PT, ha="left",
            va="bottom", style="italic", zorder=6)
    # the points
    j, p, g, dp = d["journal"], d["preprint"], d["airy"], d["design"]
    jx, jy = j["position_correlation_nm"], j["momentum_correlation_per_um"]
    ax.errorbar([jx], [jy], xerr=[JOURNAL_ERR_NM], yerr=[JOURNAL_ERR_PER_UM], fmt="none", ecolor=th.s(1),
                elinewidth=S.HAIR_PT * 1.4, capsize=3, zorder=3)
    S.dot(ax, [jx], [jy], th.s(1), th, zorder=4)
    S.dot(ax, [p["position_correlation_nm"]], [p["momentum_correlation_per_um"]], th.s(1), th, filled=False, zorder=4)
    S.dot(ax, [g["position_correlation_nm"]], [g["momentum_correlation_per_um"]], th.s(2), th, marker="D", size_px=8.0, zorder=4)
    S.dot(ax, [dp["position_correlation_nm"]], [dp["momentum_correlation_per_um"]], th.s(3), th, marker="s", size_px=8.0, zorder=4)
    lab = dict(color=th.ink2, fontsize=S.SMALL_PT, bbox=box, zorder=6, linespacing=1.3)
    vp = r"$\Delta x_-^2\Delta k_+^2$"
    ax.text(jx, 0.405, f"measured, journal (2026)\n{jx:.0f} ± {JOURNAL_ERR_NM:.0f} nm, {jy:.3f} ± {JOURNAL_ERR_PER_UM} rad/µm\n"
            f"{vp} = {j['variance_product']:.3f}", ha="center", va="top", **lab)
    ax.annotate(f"preprint (2025, superseded)\n{p['position_correlation_nm']:.0f} nm, "
                f"{p['momentum_correlation_per_um']:.3f} → {PREPRINT_REPORTED:.3f} (reported)",
                (p["position_correlation_nm"], p["momentum_correlation_per_um"]), xytext=(2150, 0.98),
                ha="center", va="bottom", arrowprops=dict(arrowstyle="-", color=th.ink2, lw=S.HAIR_PT, shrinkA=2,
                                                          shrinkB=6), **lab)
    ax.text(g["position_correlation_nm"], 0.6, f"scalar-Airy reference, same optics\n{g['position_correlation_nm']:.0f} nm, "
            f"{g['momentum_correlation_per_um']:.3f} → {g['variance_product']:.3f}", ha="center", va="bottom", **lab)
    ax.text(dp["position_correlation_nm"], 0.405, f"assumed design point\nNA {d['design_na']:.2f}, its floor "
            f"{d['design_dx']:.0f} nm\n{dp['position_correlation_nm']:.0f} nm, "
            f"{dp['momentum_correlation_per_um']:.3f} → {dp['variance_product']:.4f}", ha="center", va="top", **lab)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_xticks([50, 100, 200, 500, 1000, 2000])
    ax.set_xticklabels(["50", "100", "200", "500", "1000", "2000"])
    ax.set_yticks([0.05, 0.1, 0.2, 0.5, 1, 2])
    ax.set_yticklabels(["0.05", "0.1", "0.2", "0.5", "1", "2"])
    ax.minorticks_off()
    ax.set_xlabel(r"Position correlation $\Delta x_- = \Delta(x_e - x_\gamma)$ at the emitter (nm)")
    ax.set_ylabel(r"Momentum correlation $\Delta k_+ = \Delta(k_e + k_\gamma)$ (rad/µm)")
    ax.set_title("Electron–photon pairs on the separability plane")
    handles = [Line2D([], [], color=th.s(1), marker="o", linestyle="none", markersize=S.MARKER_PT,
                      markeredgecolor=th.surface),
               Line2D([], [], color=th.s(1), marker="o", linestyle="none", markersize=S.MARKER_PT,
                      markerfacecolor=th.surface),
               Line2D([], [], color=th.s(2), marker="D", linestyle="none", markersize=S.MARKER_PT * 0.95,
                      markeredgecolor=th.surface),
               Line2D([], [], color=th.s(3), marker="s", linestyle="none", markersize=S.MARKER_PT * 0.95,
                      markeredgecolor=th.surface),
               Rectangle((0, 0), 1, 1, facecolor=th.band, edgecolor=th.axis, hatch="////", linewidth=0)]
    leg = ax.legend(handles, ["measured (journal)", "preprint, superseded", "computed: scalar-Airy reference",
                              "assumed design point", "below the experiment's floors"], loc="upper right",
                    fontsize=S.SMALL_PT, frameon=True, framealpha=0.9, facecolor=th.surface, edgecolor="none")
    leg.set_zorder(7)
    fig.tight_layout()
    fig.canvas.draw()
    _along(ax, 640.0, lambda x: 1e3 / x, f"separable states: {DX}·{DK} ≥ 1", th, above=True, colour=th.ink)
    _along(ax, 400.0, lambda x: 0.5e3 / x, f"Reid (EPR steering): {DX}·{DK} < ½", th, above=True, colour=th.ink2)
    return fig


register(FigureSpec(
    name="ghost-epr-witness",
    group=GROUP,
    compute=witness_compute,
    draw=witness_draw,
    alt="Log-log plane of position against momentum correlation: the measured electron-photon pair (1164 nm, "
        "0.487 rad/µm, product 0.321) lies below the separable boundary, as do the superseded preprint value, a "
        "scalar-Airy reference of the same optics and an assumed design point; hatched: the floors.",
    caption="<strong>The measured pairs sit below the separable boundary: they are entangled.</strong> "
            "Every separable state lies on or above Δx₋·Δk₊ = 1; the journal widths of Preimesberger et al. "
            "(2026), upper bounds with their published errors, give Δx₋²·Δk₊² = 0.321 (the hollow preprint point, "
            "reported as 0.502 ± 0.047, is superseded), while the scalar-Airy reference of the same NA 0.17 optics (707 nm, a "
            "convention, not a limit) and the assumed design point (207 nm, NA 0.58, not a measurement) are "
            "computed. Hatched: the experiment's uncertainty floors, Δx₋ ≥ 1/(2k_max + Δk₊) drawn as a curve "
            "(229 nm at the measured Δk₊, 257 nm as Δk₊ → 0) and Δk₊ ≥ 1/R = 0.087 rad/µm; the dashed line is "
            "Reid's steering criterion, which the measured widths alone do not meet. "
            + _model("published widths as reported; the witness and the floors are closed forms"),
    pages=("processes/ghost-lithography.md", "future/quantum-and-exotic.md"),
))


# ---------------------------------------------------------------------------
# 2. Poisson against counted: one seeded exposure of 16 nm lines
# ---------------------------------------------------------------------------

EXPOSE_DOSE = 20.0          # µC/cm²: low enough that the roughness difference is visible
EXPOSE_BLUR = 3.0           # nm resist blur (≥ the 1 nm address pixel, as the sampler requires)
EXPOSE_GRID = 128
EXPOSE_REALIZATIONS = 16
EXPOSE_SEED = 2026
#: Squared coefficient of variation of the energy one primary deposits, for the diluted (non-best-case) ratio.
DEPOSIT_CV2 = 5.0


def _edge_trace(dose: np.ndarray, expected: np.ndarray, x: np.ndarray, threshold: float, x_ref: float):
    """Threshold crossing nearest ``x_ref`` in every row of ``dose``, minus the noise-free crossing of that row."""
    def crossing(row: np.ndarray, near: float) -> float:
        s = row - threshold
        idx = np.nonzero(np.signbit(s[:-1]) != np.signbit(s[1:]))[0]
        if idx.size == 0:
            return float("nan")
        xc = x[idx] + (x[idx + 1] - x[idx]) * s[idx] / (s[idx] - s[idx + 1])
        return float(xc[np.argmin(np.abs(xc - near))])

    ref = np.array([crossing(r, x_ref) for r in expected])
    out = np.array([crossing(r, e) for r, e in zip(dose, ref)])
    return out - ref, float(np.nanmean(ref))


def exposure_compute(fast: bool):
    h = _huv()
    r = h.simulate_ghost_lithography(16.0, 32.0, preset="membrane", architecture="addressed",
                                     dose_uc_cm2=EXPOSE_DOSE, resist_blur_nm=EXPOSE_BLUR,
                                     grid_size=64 if fast else EXPOSE_GRID, pixel_nm=1.0,
                                     realizations=4 if fast else EXPOSE_REALIZATIONS, seed=EXPOSE_SEED)
    e = r.exposure
    expected = np.array(e.expected_dose, dtype=float)
    poisson = np.array(e.poisson_dose, dtype=float)
    counted = np.array(e.writer_dose, dtype=float)
    ny, nx = expected.shape
    xmin, xmax, ymin, ymax = e.extent_nm
    x = xmin + (np.arange(nx) + 0.5) * e.pixel_nm
    y = ymin + (np.arange(ny) + 0.5) * e.pixel_nm
    # the rising edge nearest the field centre: the left edge of the central space
    mid = expected[ny // 2]
    up = np.nonzero((mid[:-1] < e.threshold) & (mid[1:] >= e.threshold))[0]
    x_ref = float(x[up[np.argmin(np.abs(x[up]))]])
    dp, edge_x = _edge_trace(poisson, expected, x, e.threshold, x_ref)
    dc, _ = _edge_trace(counted, expected, x, e.threshold, x_ref)
    ratio_pred = float(e.predicted_noise_ratio)
    ratio_meas = float(e.measured_noise_ratio)
    # a best case: the count fixes the primaries, not the energy each deposits (CV² of the deposit per primary)
    ratio_cv2 = float(h._native.energy_deposition_noise_ratio(ratio_pred, DEPOSIT_CV2))
    ler_p_cf, ler_c_cf = float(r.derived["ler_poisson_3sigma"]), float(r.derived["ler_writer_3sigma"])
    out = {
        "expected": expected, "poisson_noise": poisson - expected, "counted_noise": counted - expected,
        "poisson": poisson, "counted": counted, "extent": (xmin, xmax, ymin, ymax), "y": y,
        "dp": dp, "dc": dc, "edge_x": edge_x, "threshold": float(e.threshold),
        "ratio_pred": ratio_pred, "ratio_meas": ratio_meas, "ratio_cv2": ratio_cv2,
        "ler_p_cf": ler_p_cf, "ler_c_cf": ler_c_cf,
        "ler_p_mc": float(e.poisson["ler_3sigma_nm"]), "ler_c_mc": float(e.writer["ler_3sigma_nm"]),
        "rows": int(e.writer["rows_measured"]), "fano": float(r.fano_factor),
        "address_blur": float(r.image.address_blur_nm), "dose": EXPOSE_DOSE, "blur": EXPOSE_BLUR,
        "realizations": int(r.config["realizations"]), "seed": EXPOSE_SEED,
        "contrast": float(r.image.contrast), "control": e.dose_control,
    }
    # --- physical asserts ---
    assert e.dose_control == "counted", e.dose_control
    assert abs(out["address_blur"] - 1.44) < 0.01, out["address_blur"]
    assert abs(out["fano"] - 0.658) < 2e-3, out["fano"]
    assert abs(ratio_pred - 0.7226) < 2e-4, ratio_pred                       # open fraction 0.5 included
    assert abs(ratio_pred - float(r.derived["noise_variance_ratio"])) < 1e-12
    assert abs(ratio_cv2 - (DEPOSIT_CV2 + ratio_pred) / (DEPOSIT_CV2 + 1)) < 1e-12 and abs(ratio_cv2 - 0.954) < 1e-3
    assert abs(ratio_meas / ratio_pred - 1.0) < 0.25, f"sampled noise ratio {ratio_meas:.3f} vs closed form {ratio_pred:.3f}"
    # closed-form roughness at this dose: the 100 µC/cm² values scaled by sqrt(100 / dose)
    scale = math.sqrt(100.0 / EXPOSE_DOSE)
    assert abs(ler_p_cf - 0.666 * scale) < 0.01 and abs(ler_c_cf - 0.567 * scale) < 0.01, (ler_p_cf, ler_c_cf)
    if not fast:
        assert abs(out["ler_p_mc"] / ler_p_cf - 1.0) < 0.25, (out["ler_p_mc"], ler_p_cf)
        assert abs(out["ler_c_mc"] / ler_c_cf - 1.0) < 0.25, (out["ler_c_mc"], ler_c_cf)
        assert out["ler_c_mc"] < out["ler_p_mc"], "counting did not reduce the sampled roughness"
    return out


def _cbar(fig, mappable, ax, th: S.Theme, label: str):
    """A colour bar in an inset beside ``ax`` (keeps the image axes the same size as their neighbours)."""
    cax = ax.inset_axes([1.04, 0.0, 0.05, 1.0])
    cb = fig.colorbar(mappable, cax=cax)
    cb.outline.set_edgecolor(th.axis)
    cb.outline.set_linewidth(S.HAIR_PT)
    cb.ax.tick_params(colors=th.axis, labelcolor=th.ink2, labelsize=S.SMALL_PT, width=S.HAIR_PT, length=2.5)
    cb.set_label(label, color=th.ink2, fontsize=S.SMALL_PT)
    return cb


def exposure_draw(d, th: S.Theme):
    fig = plt.figure(figsize=(S.WIDE_WIDTH, 6.0))
    top = fig.add_gridspec(1, 3, left=0.065, right=0.905, top=0.9, bottom=0.47, wspace=0.42)
    bot = fig.add_gridspec(1, 2, left=0.065, right=0.985, top=0.35, bottom=0.08, width_ratios=[2.15, 1.0], wspace=0.06)
    axa, axb, axc = (fig.add_subplot(top[0, i]) for i in range(3))
    axd = fig.add_subplot(bot[0, 0])
    axt = fig.add_subplot(bot[0, 1])
    ext = d["extent"]
    lim = float(np.percentile(np.abs(np.concatenate([d["poisson_noise"].ravel(), d["counted_noise"].ravel()])), 99.5))
    lim = math.ceil(lim * 20) / 20
    im = axa.imshow(d["expected"], origin="lower", extent=ext, cmap=S.field_cmap(), vmin=0, vmax=1.0,
                    interpolation="nearest")
    _cbar(fig, im, axa, th, "dose / clear-field dose")
    axa.contour(d["expected"], levels=[d["threshold"]], extent=ext, origin="lower", colors=[th.s(4)],
                linewidths=S.HAIR_PT * 1.2)
    axa.set_title("(a) Expected dose")
    cmap = S.diverging_cmap(th)
    for ax, key, dose, title in ((axb, "poisson_noise", "poisson", "(b) Poisson: dose noise"),
                                 (axc, "counted_noise", "counted", "(c) Counted: dose noise")):
        m = ax.imshow(d[key], origin="lower", extent=ext, cmap=cmap, vmin=-lim, vmax=lim, interpolation="nearest")
        ax.contour(d[dose], levels=[d["threshold"]], extent=ext, origin="lower", colors=[th.ink],
                   linewidths=S.HAIR_PT * 0.9)
        ax.set_title(title)
    _cbar(fig, m, axc, th, "dose − expected (clear field = 1)")
    for ax in (axa, axb, axc):
        S.image_axes(ax, th)
        ax.set_xlabel("x (nm)")
        ax.set_xticks([-50, 0, 50])
        ax.set_yticks([-50, 0, 50])
        ax.plot([d["edge_x"]], [ext[3]], marker="v", color=th.ink, markersize=S.MARKER_PT * 0.8, clip_on=False,
                linestyle="none", zorder=5)
    axa.set_ylabel("y, along the lines (nm)")
    # (d) the traced edge
    ax = axd
    S.style_axes(ax, th, grid="y")
    ax.axhline(0.0, color=th.axis, linewidth=S.HAIR_PT, zorder=1)
    ax.plot(d["y"], d["dp"], color=th.s(1), linewidth=S.LINE_PT * 0.75, zorder=3, label="Poisson")
    ax.plot(d["y"], d["dc"], color=th.s(2), linewidth=S.LINE_PT * 0.75, zorder=3, label="counted")
    ax.set_xlim(ext[2], ext[3])
    span = max(np.nanmax(np.abs(d["dp"])), np.nanmax(np.abs(d["dc"])))
    ax.set_ylim(-1.15 * span, 1.6 * span)
    ax.set_xlabel("y, along the edge marked ▾ (nm)")
    ax.set_ylabel("Edge displacement (nm)")
    ax.set_title("(d) One edge of the last field")
    ax.legend(loc="upper left", ncol=2)
    # the numbers, as a small table
    axt.axis("off")
    cols = (0.0, 0.58, 0.85)
    rows = [("3σ edge roughness", "closed form", "sampled"),
            ("Poisson", f"{d['ler_p_cf']:.2f} nm", f"{d['ler_p_mc']:.2f} nm"),
            (f"counted (F = {d['fano']:.2f})", f"{d['ler_c_cf']:.2f} nm", f"{d['ler_c_mc']:.2f} nm"),
            ("noise ratio, best case", f"{d['ratio_pred']:.3f}", f"{d['ratio_meas']:.3f}"),
            (f"noise ratio, deposit CV² = {DEPOSIT_CV2:.0f}", f"{d['ratio_cv2']:.3f}", "—")]
    yy = 0.95
    for i, row in enumerate(rows):
        if i == 3:
            yy -= 0.05
        for j, (c, cell) in enumerate(zip(cols, row)):
            ax_kw = dict(transform=axt.transAxes, va="top", fontsize=S.SMALL_PT,
                         color=th.ink if i == 0 else th.ink2, ha="left" if j == 0 else "right")
            axt.text(c if j == 0 else c + 0.12, yy, cell, fontweight="semibold" if i == 0 else "normal", **ax_kw)
        yy -= 0.14
    axt.plot([0.0, 0.97], [0.825, 0.825], transform=axt.transAxes, color=th.axis, linewidth=S.HAIR_PT)
    axt.text(0.0, -0.06, f"sampled: {d['realizations']} seeded fields, {d['rows']} rows\n"
             f"closed forms: isolated edge, linearized",
             transform=axt.transAxes, va="bottom", ha="left",
             color=th.muted, fontsize=S.SMALL_PT, linespacing=1.3)
    fig.suptitle(f"16 nm lines, 32 nm pitch · assumed addressed membrane writer · {d['dose']:.0f} µC/cm², "
                 f"{d['blur']:.0f} nm resist blur, 1 nm address pixels", x=0.065, ha="left", y=0.985,
                 fontsize=S.BASE_PT, color=th.ink2)
    return fig


register(FigureSpec(
    name="ghost-exposure-poisson-vs-counted",
    group=GROUP,
    compute=exposure_compute,
    draw=exposure_draw,
    alt="Four panels for 16 nm lines on a 32 nm pitch at 20 µC/cm²: the expected dose; the dose noise of a "
        "Poisson and of a counted exposure on one colour scale, the counted one slightly calmer; one edge traced "
        "along the line for both, 3-sigma roughness 1.49 and 1.27 nm in closed form, at best.",
    caption="<strong>At best, counting the electrons cuts the dose-noise variance by about a quarter.</strong> 16 nm lines "
            "on a 32 nm pitch, the assumed addressed membrane writer (a design point, Fano factor 0.66, address "
            "blur 1.44 nm), 20 µC/cm² and a 3 nm resist blur on 1 nm address pixels: (a) the expected dose, (b, c) "
            "the dose minus the expected dose of a Poisson and of a counted exposure (one seeded realization each, "
            "shared scale, printed edge in ink), (d) one edge of the last field, with the sampled values of 16 "
            "seeded fields beside the closed forms. The count fixes the number of primary electrons, not the "
            "energy they deposit, so the closed-form noise ratio 0.72 and the fall in 3σ roughness from 1.49 to "
            "1.27 nm (0.67 to 0.57 nm at 100 µC/cm²) are a best case: if the energy one primary deposits has "
            "a squared coefficient of variation CV² = 5, the ratio is 0.95. "
            + _model("assumed design point; electrons as counted quanta in a Gaussian blur, no scattering or "
                     "resist chemistry"),
    pages=("processes/ghost-lithography.md",),
))


# ---------------------------------------------------------------------------
# 3. Dose noise against address blur; edge roughness against dose
# ---------------------------------------------------------------------------

NOISE_BLUR = 3.0            # σ_b (nm)
NOISE_PIXEL = 1.0           # address pixel (nm)
#: σ_w / σ_b of the Monte Carlo markers. The sampler bins electrons per address pixel and refuses a counted run
#: whose address blur is below the pixel (binning would erase where an electron lands inside its pixel), so with
#: 1 nm pixels and a 3 nm resist blur the Monte Carlo is valid from σ_w/σ_b = 1/3 up; below that only the closed
#: form is drawn (compute() asserts the refusal). At 100 µC/cm² a clear pixel gets about 6 gates (≥ 0.5 required).
MC_RATIOS = (NOISE_PIXEL / NOISE_BLUR, 1.0, 3.0)
MC_GRID = 256
MC_REALIZATIONS = 16
MC_SEED = 2026
MC_DOSE = 100.0
LER_MC_DOSES = (20.0, 100.0)


def _gates(b) -> dict:
    return {"delivery_probability": b["delivery_probability"], "accidentals_per_gate": b["accidentals_per_gate"],
            "leakage_per_gate": b["leakage_per_gate"]}


def noise_compute(fast: bool):
    huv = native()
    mem = huv.HeraldedWriter.membrane_writer("addressed")
    chip = huv.HeraldedWriter.chip_probe()
    a = 0.5                                     # the half-open pattern of the pages
    bm, bc = mem.budget(a), chip.budget(a)
    dm, dc = _dq(mem, open_fraction=a), _dq(chip, open_fraction=a)
    # each writer's own dose control: a broad beam orders only the partners and shares its strays with the pattern
    # (control "counted", open fraction a); a probe puts every electron of a gate on the address ("counted_probe")
    writers = {"lossless": ("counted", {"delivery_probability": 1.0}, 1.0),
               "chip": ("counted_probe", _gates(bc), a),
               "membrane": ("counted", _gates(bm), a)}
    ratio = np.geomspace(0.1, 10.0, 121)

    def closed(key, r):
        ctl, g, of = writers[key]
        return huv.predicted_noise_ratio(ctl, address_pixel_nm=NOISE_PIXEL, address_blur_nm=float(r) * NOISE_BLUR,
                                         resist_blur_nm=NOISE_BLUR, open_fraction=of, **g)

    curves = {k: np.array([closed(k, r) for r in ratio]) for k in writers}
    fanos = {"lossless": 0.0, "chip": dc["pixel_fano_factor"], "membrane": dm["pixel_fano_factor"]}
    diluted = np.array([huv.energy_deposition_noise_ratio(float(v), DEPOSIT_CV2) for v in curves["membrane"]])
    # Monte Carlo on a clear field, inside the sampler's valid range
    n = 64 if fast else MC_GRID
    reals = 4 if fast else MC_REALIZATIONS
    design = np.ones((n, n))
    mc = {"lossless": [], "chip": []}
    for key in mc:
        ctl, g, _ = writers[key]
        for r in MC_RATIOS:
            res = huv.simulate_counted_exposure(design, NOISE_PIXEL, r * NOISE_BLUR, control=ctl, dose_uc_cm2=MC_DOSE,
                                                resist_blur_nm=NOISE_BLUR, realizations=reals, seed=MC_SEED, **g)
            mc[key].append((r, float(res.measured_noise_ratio), float(res.predicted_noise_ratio)))
    refused = False
    try:
        huv.simulate_counted_exposure(design, NOISE_PIXEL, 0.5 * NOISE_PIXEL, control="counted",
                                      dose_uc_cm2=MC_DOSE, resist_blur_nm=NOISE_BLUR, realizations=1, seed=MC_SEED)
    except ValueError:
        refused = True
    # edge roughness against dose (closed forms through derived_quantities, cross-checked by the bare formulas)
    doses = np.geomspace(10.0, 1000.0, 41)
    ler = {}
    for key, w in (("membrane", mem), ("chip", chip)):
        pois, cnt = [], []
        for dose in doses:
            q = _dq(w, open_fraction=a, address_pixel_nm=NOISE_PIXEL, dose_uc_cm2=float(dose), resist_blur_nm=NOISE_BLUR)
            pois.append(q["ler_poisson_3sigma"])
            cnt.append(q["ler_writer_3sigma"])
        ler[key] = (np.array(pois), np.array(cnt))
    blur = {"membrane": mem.address_blur_nm(), "chip": chip.address_blur_nm()}
    nr = {"membrane": dm["noise_variance_ratio"], "chip": dc["noise_variance_ratio"]}
    nr_cv2 = {k: huv.energy_deposition_noise_ratio(v, DEPOSIT_CV2) for k, v in nr.items()}
    # sampled roughness of the membrane writer: 16 nm lines, the exposure figure's settings
    h = _huv()
    ler_mc = []
    for dose in LER_MC_DOSES:
        r = h.simulate_ghost_lithography(16.0, 32.0, preset="membrane", architecture="addressed", dose_uc_cm2=dose,
                                         resist_blur_nm=NOISE_BLUR, grid_size=64 if fast else EXPOSE_GRID,
                                         pixel_nm=NOISE_PIXEL, realizations=reals, seed=MC_SEED)
        ler_mc.append((dose, float(r.ler_poisson_3sigma_nm), float(r.ler_writer_3sigma_nm)))
    # --- physical asserts ---
    assert refused, "the sampler accepted a counted run with an address blur below the pixel"
    assert abs(fanos["membrane"] - 0.656) < 2e-3 and abs(fanos["chip"] - 0.448) < 2e-3, fanos
    assert abs(nr["membrane"] - 0.7226) < 2e-4 and abs(nr["chip"] - 0.6201) < 2e-4, nr
    assert abs(nr_cv2["membrane"] - 0.954) < 1e-3, nr_cv2
    # the caption's equivalent doses (dose / ratio): 1.4, 1.6 and, diluted, 1.05
    assert round(1 / nr["membrane"], 1) == 1.4 and round(1 / nr["chip"], 1) == 1.6, nr
    assert round(1 / nr_cv2["membrane"], 2) == 1.05, nr_cv2
    for key in writers:   # each control's curve is the generic closed form at that writer's pixel Fano factor
        generic = np.array([huv.noise_variance_ratio(fanos[key], NOISE_PIXEL, float(r) * NOISE_BLUR, NOISE_BLUR)
                            for r in ratio])
        assert np.allclose(curves[key], generic, rtol=0, atol=1e-9), key
        assert abs(curves[key][-1] - 1.0) < 0.02, (key, curves[key][-1])
        assert np.all(np.diff(curves[key]) >= -1e-12), f"{key}: ratio not monotone in the address blur"
        small = 1.0 - (1.0 - fanos[key]) / (1.0 + ratio ** 2)      # the a → 0 limit
        assert np.all(curves[key] >= small - 1e-12), f"{key}: pixel averaging cannot beat the a → 0 limit"
    for key in ("membrane", "chip"):
        bx = blur[key] / NOISE_BLUR
        assert abs(closed(key, bx) - nr[key]) < 1e-12, (key, closed(key, bx), nr[key])
    for key, pts in mc.items():
        for r, meas, pred in pts:
            assert abs(pred - closed(key, r)) < 1e-9, (key, r, pred)
            if not fast:
                assert abs(meas / pred - 1.0) < 0.25, f"{key} σ_w/σ_b = {r:.2f}: sampled {meas:.4f} vs {pred:.4f}"
    i100 = int(np.argmin(np.abs(doses - 100.0)))
    assert abs(ler["membrane"][0][i100] - 0.666) < 2e-3 and abs(ler["membrane"][1][i100] - 0.566) < 2e-3
    assert abs(ler["chip"][0][i100] - 0.722) < 2e-3 and abs(ler["chip"][1][i100] - 0.568) < 2e-3
    for key in ("membrane", "chip"):
        n_bar = 100.0 * 0.0624150907  # electrons per nm² at 100 µC/cm²
        sigma = huv.shot_noise_edge_sigma_nm(n_bar, blur[key], NOISE_BLUR)
        assert abs(3 * sigma - ler[key][0][i100]) < 1e-9 and abs(3 * sigma * math.sqrt(nr[key]) - ler[key][1][i100]) < 1e-9
    if not fast:
        for dose, lp, lc in ler_mc:
            s = math.sqrt(100.0 / dose)
            assert abs(lp / (ler["membrane"][0][i100] * s) - 1.0) < 0.25, (dose, lp)
            assert abs(lc / (ler["membrane"][1][i100] * s) - 1.0) < 0.25, (dose, lc)
    return {"ratio": ratio, "curves": curves, "diluted": diluted, "fanos": fanos, "mc": mc, "doses": doses,
            "ler": ler, "blur": blur, "nr": nr, "nr_cv2": nr_cv2, "ler_mc": ler_mc, "reals": reals,
            "mc_min": MC_RATIOS[0]}


def noise_draw(d, th: S.Theme):
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(S.WIDE_WIDTH, 5.3), gridspec_kw={"wspace": 0.24})
    for a in (ax, bx):
        S.style_axes(a, th, grid="both")
    colours = {"lossless": th.s(3), "chip": th.s(2), "membrane": th.s(1)}
    ax.set_xscale("log")
    # where the Monte Carlo is valid: address blur at least one 1 nm address pixel
    ax.axvspan(0.1, d["mc_min"], color=th.band, alpha=0.6, linewidth=0, zorder=0.3)
    ax.axvline(d["mc_min"], color=th.ink2, linewidth=S.HAIR_PT * 1.2, linestyle=(0, (1.5, 2.5)), zorder=1)
    ax.text(0.107, 0.885, "closed\nform only\n" r"($\sigma_w$ < pixel)", ha="left", va="top",
            color=th.ink2, fontsize=S.SMALL_PT, linespacing=1.3)
    for key in ("lossless", "chip", "membrane"):
        ax.plot(d["ratio"], d["curves"][key], color=colours[key], zorder=3)
    ax.plot(d["ratio"], d["diluted"], color=colours["membrane"], linewidth=S.LINE_PT * 0.8,
            linestyle=(0, (1.5, 2.0)), zorder=3)
    for key in ("lossless", "chip"):
        xs = [p[0] for p in d["mc"][key]]
        ys = [p[1] for p in d["mc"][key]]
        S.dot(ax, xs, ys, colours[key], th, filled=False, zorder=4, size_px=9.0)
    for key in ("membrane", "chip"):   # the two writers' operating points
        S.dot(ax, [d["blur"][key] / NOISE_BLUR], [d["nr"][key]], colours[key], th, zorder=5)
    fm, fc = d["fanos"]["membrane"], d["fanos"]["chip"]
    lab = dict(color=th.ink2, fontsize=S.SMALL_PT)
    handles = [Line2D([], [], color=colours["membrane"]), Line2D([], [], color=colours["chip"]),
               Line2D([], [], color=colours["lossless"]),
               Line2D([], [], color=colours["membrane"], linewidth=S.LINE_PT * 0.8, linestyle=(0, (1.5, 2.0))),
               Line2D([], [], color=th.ink2, marker="o", linestyle="none", markersize=S.MARKER_PT * 0.95,
                      markerfacecolor=th.surface, markeredgewidth=1.2),
               Line2D([], [], color=th.ink2, marker="o", linestyle="none", markersize=S.MARKER_PT,
                      markeredgecolor=th.surface)]
    ax.legend(handles, [f"F = {fm:.2f}: membrane writer (assumed)", f"F = {fc:.2f}: chip-fed probe (assumed)",
                        "F = 0: lossless channel", f"membrane, deposit CV² = {DEPOSIT_CV2:.0f}",
                        "Monte Carlo, seeded", "operating point"],
              loc="upper left", bbox_to_anchor=(-0.02, -0.13), ncol=2, columnspacing=1.2)
    ax.text(0.97, 0.03, r"small-pixel limit $1 - (1 - F)\,\sigma_b^2/(\sigma_b^2 + \sigma_w^2)$" "\n"
            rf"$\sigma_b$ = {NOISE_BLUR:.0f} nm, {NOISE_PIXEL:.0f} nm address pixels",
            transform=ax.transAxes, ha="right", va="bottom", linespacing=1.4, **lab)
    ax.set_xlim(0.1, 10)
    ax.set_ylim(0, 1.05)
    ax.set_xticks([0.1, 0.3, 1, 3, 10])
    ax.set_xticklabels(["0.1", "0.3", "1", "3", "10"])
    ax.minorticks_off()
    ax.set_xlabel(r"Address blur / resist blur  $\sigma_w/\sigma_b$")
    ax.set_ylabel("Dose-noise variance / Poisson")
    ax.set_title("(a) Counting helps only beyond the address blur")
    # (b) roughness against dose
    bx.set_xscale("log")
    bx.set_yscale("log")
    doses = d["doses"]
    for key in ("membrane", "chip"):
        pois, cnt = d["ler"][key]
        bx.plot(doses, pois, color=S.mix(colours[key], th.surface, 0.45), linewidth=S.LINE_PT * 0.7, zorder=2)
        bx.plot(doses, cnt, color=colours[key], zorder=3 if key == "membrane" else 2.5,
                linestyle="-" if key == "membrane" else (0, (1.5, 2.5)))
    for dose, lp, lc in d["ler_mc"]:
        S.dot(bx, [dose], [lp], S.mix(colours["membrane"], th.surface, 0.45), th, filled=False, zorder=4)
        S.dot(bx, [dose], [lc], colours["membrane"], th, filled=False, zorder=4)
    S.limit_line(bx, 100.0, th, "100 µC/cm²", axis="x", where=0.97, side="left", va="top")
    bx.set_xlim(10, 1000)
    bx.set_ylim(0.15, 3.0)
    bx.set_xticks([10, 30, 100, 300, 1000])
    bx.set_xticklabels(["10", "30", "100", "300", "1000"])
    bx.set_yticks([0.2, 0.3, 0.5, 1, 2])
    bx.set_yticklabels(["0.2", "0.3", "0.5", "1", "2"])
    bx.minorticks_off()
    bx.set_xlabel("Dose (µC/cm²)")
    bx.set_ylabel("Edge roughness, 3σ (nm)")
    bx.set_title("(b) Shot-noise roughness of an edge")
    bm, bc = d["blur"]["membrane"], d["blur"]["chip"]
    j = int(np.argmin(np.abs(doses - 100.0)))
    pm, cm = d["ler"]["membrane"][0][j], d["ler"]["membrane"][1][j]
    pc, cc = d["ler"]["chip"][0][j], d["ler"]["chip"][1][j]
    i = len(doses) - 1
    S.end_labels(bx, [
        (doses[i], d["ler"]["chip"][0][i], f"Poisson, {bc:.0f} nm probe"),
        (doses[i], d["ler"]["membrane"][0][i], f"Poisson, {bm:.2f} nm blur"),
        (doses[i], d["ler"]["membrane"][1][i], "counted, both writers"),
    ], th, dx_px=6, min_gap_px=13)
    bx.text(0.03, 0.13, "counted lines coincide\n(membrane solid,\nchip probe dotted)", transform=bx.transAxes,
            ha="left", va="bottom", linespacing=1.35, **lab)
    bx.text(0.97, 0.97, f"at 100 µC/cm², 3σ:\nmembrane {pm:.2f} → {cm:.2f} nm\nchip probe {pc:.2f} → {cc:.2f} nm",
            transform=bx.transAxes, ha="right", va="top", linespacing=1.35, **lab)
    handles = [Line2D([], [], color=th.ink2, marker="o", linestyle="none", markersize=S.MARKER_PT * 0.95,
                      markerfacecolor=th.surface, markeredgewidth=1.2)]
    bx.legend(handles, ["sampled (membrane)"], loc="lower left")
    return fig


register(FigureSpec(
    name="ghost-noise-vs-address-blur",
    group=GROUP,
    compute=noise_compute,
    draw=noise_draw,
    alt="Left: dose-noise variance over Poisson against address blur over resist blur for Fano factors 0, 0.45 "
        "and 0.66, rising to 1 once the address blur exceeds the resist blur, Monte Carlo markers on the lines, a "
        "dotted diluted curve near 1. Right: 3-sigma edge roughness against dose, Poisson and counted.",
    caption="<strong>A count is worth something only on scales longer than the address blur, and only at best."
            "</strong> (a) The closed-form dose-noise variance of a counted exposure relative to Poisson (3 nm "
            "resist blur, 1 nm address pixels) for the lossless limit and the pixel Fano factors of the two assumed "
            "design points (filled: their operating points), with hollow Monte Carlo markers (one seeded run each, "
            "16 fields of 256 × 256 pixels) within 25 % of the lines where the sampler is valid, from an address "
            "blur of one pixel up (shaded: closed form only); (b) the closed-form 3σ edge roughness against dose, "
            "Poisson (pale) and counted, with sampled 16 nm line exposures of the membrane writer (hollow). All of "
            "this counts primary electrons and is a best case: if the energy one primary deposits has a squared "
            "coefficient of variation CV² = 5, the "
            "membrane's ratio 0.72 becomes 0.95 (dotted), and its gain, worth 1.4 times the dose (1.6 for the "
            "probe), shrinks to 1.05 times (1.07). "
            + _model("closed forms with seeded Monte Carlo markers; primary-counting noise only"),
    pages=("processes/ghost-lithography.md",),
))


# ---------------------------------------------------------------------------
# 4. The current ladder
# ---------------------------------------------------------------------------

LADDER_DOSE = 100.0   # µC/cm²


def ladder_compute(fast: bool):
    huv = native()
    writers = (("membrane", huv.HeraldedWriter.membrane_writer("addressed")), ("chip", huv.HeraldedWriter.chip_probe()))
    out: dict = {"writers": {}}
    for key, w in writers:
        b = w.budget(0.5)
        full = w.budget(1.0)
        dq = _dq(w, open_fraction=0.5, address_pixel_nm=1.0, dose_uc_cm2=LADDER_DOSE, resist_blur_nm=3.0)
        # the addressed writer waits for its slowest pixel: 2.51 for this half-open field (time per µm²), and the
        # factor of a fully open field for the wafer time (charge of a fully exposed wafer)
        fill = dq.get("quota_fill_time_factor", 1.0)
        fill_full = _dq(w, open_fraction=1.0, address_pixel_nm=1.0, dose_uc_cm2=LADDER_DOSE,
                        resist_blur_nm=3.0).get("quota_fill_time_factor", 1.0)
        stages = [("beam at the emitter", b["electron_rate_hz"]),
                  ("pairs into the collection optics", b["pair_rate_hz"]),
                  ("heralds accepted (photons)", b["herald_rate_hz"]),
                  ("electrons delivered to the resist", b["delivered_rate_hz"])]
        out["writers"][key] = {
            "stages": [(name, rate, rate * ELECTRON_CHARGE_C) for name, rate in stages],
            "delivered_pa": b["delivered_current_pa"], "full_pa": full["delivered_current_pa"],
            "wafer_years": dq["wafer_time_years"], "fill": fill, "fill_full": fill_full,
            "time_per_um2": dq["time_per_um2"],
            "beam_pa": w.source.beam_current_pa,
        }
        # charge over the full-acceptance current, times the quota-fill wait, re-evaluated here
        t = fill_full * LADDER_DOSE * 1e-6 * WAFER_CM2 / (full["delivered_current_pa"] * 1e-12) / SECONDS_PER_YEAR
        assert abs(t / dq["wafer_time_years"] - 1.0) < 1e-6, (key, t, dq["wafer_time_years"])
        assert abs(b["delivered_rate_hz"] * ELECTRON_CHARGE_C * 1e12 - b["delivered_current_pa"]) < 1e-6 * b["delivered_current_pa"] + 1e-12
        rates = [r for _, r in stages]
        assert all(a >= c for a, c in zip(rates, rates[1:])), f"{key}: the ladder must descend"
    refs = {"probe": 1e-9, "multibeam": MULTI_BEAM_A}
    out["refs"] = {k: (i, LADDER_DOSE * 1e-6 * WAFER_CM2 / i) for k, i in refs.items()}   # (A, seconds)
    m, c = out["writers"]["membrane"], out["writers"]["chip"]
    # --- physical asserts (the numbers on the quantum page) ---
    assert abs(m["beam_pa"] - 1000.0) < 1e-9 and abs(c["beam_pa"] - 1000.0) < 1e-9
    assert abs(m["delivered_pa"] - 0.0111) < 2e-4 and abs(m["full_pa"] - 0.0223) < 5e-4, (m["delivered_pa"], m["full_pa"])
    assert abs(m["fill"] - 2.51) < 0.01 and abs(m["time_per_um2"] - 226.0) < 1.0, (m["fill"], m["time_per_um2"])
    assert abs(m["wafer_years"] / 2.6e5 - 1.0) < 0.02, m["wafer_years"]
    assert c["fill"] == 1.0 and c["fill_full"] == 1.0, "only the addressed writer reports a quota-fill wait"
    assert 2.5 < m["fill_full"] < 2.7, m["fill_full"]
    assert abs(c["delivered_pa"] - 6.46) < 0.01 and abs(c["wafer_years"] - 347.0) < 1.0, (c["delivered_pa"], c["wafer_years"])
    assert abs(out["refs"]["probe"][1] / SECONDS_PER_YEAR - 2.24) < 0.01, out["refs"]["probe"]
    assert abs(out["refs"]["multibeam"][1] / 3600 - 19.6) < 0.1, out["refs"]["multibeam"]
    out["dose"] = LADDER_DOSE
    return out


def _amp(a: float) -> str:
    for scale, unit in ((1e-6, "µA"), (1e-9, "nA"), (1e-12, "pA"), (1e-15, "fA")):
        if a >= scale * 0.999:
            v = a / scale
            return f"{v:.3g} {unit}"
    return f"{a / 1e-18:.3g} aA"


def _years(seconds: float) -> str:
    y = seconds / SECONDS_PER_YEAR
    if y < 1:
        return f"{seconds / 3600:.0f} hours"
    if y < 1e3:
        return f"{y:.3g} years"
    return f"{S.sci(y, 2)} years"


#: Type sizes of the ladder (pt): it is read at page width, so a step above the shared chart sizes.
LADDER_PT, LADDER_HEAD_PT = 10.5, 11.0


def ladder_draw(d, th: S.Theme):
    fig, ax = plt.subplots(figsize=(S.FULL_WIDTH, 6.6))
    S.style_axes(ax, th, grid="x")
    ax.set_xscale("log")
    x0, x1 = 1e-16, 3e-5
    ax.set_xlim(x0, x1)
    groups = (("membrane", "Membrane writer, addressed, half-open pattern (assumed design point)", th.s(1)),
              ("chip", "Scanned probe, photonic-chip source (assumed design point)", th.s(2)))
    box = dict(boxstyle="square,pad=0.1", facecolor=th.surface, edgecolor="none")
    y = 0.0
    ticks, labels, heads = [], [], []
    for key, title, colour in groups:
        w = d["writers"][key]
        heads.append((y + 0.25, title))
        y -= 0.85
        for i, (name, rate, amps) in enumerate(w["stages"]):
            last = i == len(w["stages"]) - 1
            S.rounded_bars(ax, [y], [amps], colour if last else S.mix(colour, th.surface, 0.35), th,
                           thickness_px=16, base=x0)
            txt = f"{_amp(amps)}  ·  {S.sci(rate, 2)} /s"
            if last:
                txt += f"\nwafer at {d['dose']:.0f} µC/cm²: {_years(w['wafer_years'] * SECONDS_PER_YEAR)}"
                if key == "membrane":
                    txt += (f"\n({_amp(w['full_pa'] * 1e-12)} with every herald accepted,\n"
                            f"× {w['fill_full']:.2f} waiting for the slowest pixel)")
            multi = txt.count("\n") > 1
            S.end_label(ax, amps, y, txt, th, dx_px=6, dy_px=11 if multi else 0, va="top" if multi else "center",
                        linespacing=1.25, zorder=4, fontsize=LADDER_PT, bbox=box)
            ticks.append(y)
            labels.append(name)
            y -= 1.0 if not (last and key == "membrane") else 1.75
        y -= 0.35
    # the references: hollow, dashed, in their own group (published or arithmetic, not model output)
    heads.append((y + 0.25, "References, not model output: charge over current, D·A/I"))
    y -= 0.85
    for key, name, note in (("probe", "ungated 1 nA probe", "1 nA"),
                            ("multibeam", "multi-beam mask writer (published)", "up to 1 µA in total")):
        amps, secs = d["refs"][key]
        bar = S.RoundedBar(y, amps, x0, 22.0, 4.0, True, facecolor="none", edgecolor=th.ink2,
                           linewidth=S.HAIR_PT * 1.4, linestyle=(0, (4, 3)), zorder=2)
        ax.add_patch(bar)
        ax.annotate(f"{note}  ·  wafer: {_years(secs)}", (x0, y), xytext=(8 * 72 / S.LOGICAL_DPI, 0),
                    textcoords="offset points", ha="left", va="center", color=th.ink2, fontsize=LADDER_PT)
        ticks.append(y)
        labels.append(name)
        y -= 1.0
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels, fontsize=LADDER_PT)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_ylim(y + 0.45, 0.6)
    for yy, title in heads:
        ax.text(x0, yy, title, ha="left", va="center", color=th.ink, fontsize=LADDER_HEAD_PT, fontweight="semibold",
                zorder=4, bbox=box)
    ax.set_xticks([1e-15, 1e-12, 1e-9, 1e-6])
    ax.set_xticklabels(["1 fA", "1 pA", "1 nA", "1 µA"], fontsize=LADDER_PT)
    ax.set_xlabel("Rate as a current: particles per second × e", fontsize=LADDER_PT)
    fig.tight_layout()
    return fig


def _offset_px(ax, dx: float, dy: float):
    from matplotlib.transforms import offset_copy  # noqa: PLC0415

    return offset_copy(ax.transData, fig=ax.figure, x=dx * 72 / S.LOGICAL_DPI, y=dy * 72 / S.LOGICAL_DPI, units="points")


register(FigureSpec(
    name="ghost-current-ladder",
    group=GROUP,
    compute=ladder_compute,
    draw=ladder_draw,
    alt="Log bars from a 1 nA beam down to the electrons delivered: 11 fA for the assumed membrane writer, 6.5 pA "
        "for the assumed chip-fed probe, with hollow dashed references at 1 nA and 1 µA and the time a 300 mm "
        "wafer's charge takes at 100 µC/cm²: 260,000 years, 347 years, 2.2 years, 20 hours.",
    caption="<strong>Heralding spends the beam current: 1 nA becomes femtoamperes or picoamperes.</strong> Each bar "
            "is a rate of the counting budget, as a current, for the two assumed design points (no such writer "
            "exists): beam, pairs into the collection optics, accepted heralds and delivered electrons, with the "
            "time the charge of a full 300 mm wafer takes at 100 µC/cm² (charge over the current delivered when "
            "every herald is accepted, and for the addressed writer × 2.58 for the wait for a field's slowest "
            "pixel). The hollow dashed bars are references, not model output: an ungated 1 nA probe and the "
            "published total of up to 1 µA of a multi-beam mask writer, both D·A/I. "
            + _model("assumed design points; charge over current, no other overheads"),
    pages=("future/quantum-and-exotic.md",),
))
