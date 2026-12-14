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
            "Separable states lie on or above Δx₋·Δk₊ = 1; the journal widths of Preimesberger et al. (2026) give "
            "Δx₋²·Δk₊² = 0.321 (hollow: the superseded preprint), while the scalar-Airy reference (707 nm) and the "
            "assumed design point (207 nm) are computed, not measured. Hatched: the experiment's uncertainty floors; "
            "dashed: Reid's steering criterion, which the measured widths alone do not meet. "
            + _model("published widths as reported; the witness and the floors are closed forms"),
    pages=("processes/ghost-lithography.md",),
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
    # 8 in wide (labels ≥ 9 px at the 688 px column): the table goes under the edge trace
    fig = plt.figure(figsize=(8.0, 7.6))
    top = fig.add_gridspec(1, 3, left=0.08, right=0.895, top=0.91, bottom=0.6, wspace=0.5)
    bot = fig.add_gridspec(2, 1, left=0.08, right=0.97, top=0.49, bottom=0.03, height_ratios=[1.0, 0.62], hspace=0.42)
    axa, axb, axc = (fig.add_subplot(top[0, i]) for i in range(3))
    axd = fig.add_subplot(bot[0, 0])
    axt = fig.add_subplot(bot[1, 0])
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
    cols = (0.0, 0.3, 0.44)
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
        yy -= 0.19
    axt.plot([0.0, 0.56], [0.77, 0.77], transform=axt.transAxes, color=th.axis, linewidth=S.HAIR_PT)
    axt.text(0.64, 0.95, f"sampled: {d['realizations']} seeded fields, {d['rows']} rows\n"
             f"closed forms: isolated edge, linearized",
             transform=axt.transAxes, va="top", ha="left",
             color=th.muted, fontsize=S.SMALL_PT, linespacing=1.3)
    fig.suptitle(f"16 nm lines, 32 nm pitch · assumed addressed membrane writer · {d['dose']:.0f} µC/cm², "
                 f"{d['blur']:.0f} nm resist blur, 1 nm address pixels", x=0.08, ha="left", y=0.99,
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
    caption="<strong>At best, counting the electrons cuts the dose-noise variance by about a quarter.</strong> 16 nm "
            "lines on a 32 nm pitch at 20 µC/cm² from the assumed addressed membrane writer: (a) expected dose, "
            "(b, c) Poisson and counted dose noise, one seeded realization each, (d) one traced edge. The ratio 0.72 and the fall in 3σ roughness from 1.49 to 1.27 nm are a "
            "best case: the count fixes the number of primary electrons, not the energy each deposits (CV² = 5 gives "
            "0.95). "
            + _model("assumed design point; electrons as counted quanta in a Gaussian blur, no scattering or "
                     "resist chemistry"),
    pages=("processes/ghost-lithography.md",),
))


# ---------------------------------------------------------------------------
# 2b. The ghost image: the experiment's grating, its image and its background
# ---------------------------------------------------------------------------

#: The published experiment's grating referred to the sample: 38.5 µm imaged 9.5 times (PairSource.tu_wien_2026 /
#: GhostOptics.photon_magnification) is a 4.05 µm period there; half open, as on the page.
IMAGE_MASK_PERIOD_UM = 38.5
IMAGE_GRID = 128
IMAGE_PERIODS = 4


def image_compute(fast: bool):
    huv = native()
    w = huv.HeraldedWriter.tu_wien_2026()
    mag = float(w.optics.photon_magnification)
    pitch = IMAGE_MASK_PERIOD_UM * 1e3 / mag                         # nm at the sample
    mask = huv.MaskConfig.line_space(cd_nm=pitch / 2, pitch_nm=pitch)
    n = 64 if fast else IMAGE_GRID
    grid = mask.commensurate_grid(size=n, target_pixel_nm=IMAGE_PERIODS * pitch / n)
    design = np.clip(np.asarray(mask.rasterize_intensity(grid), dtype=float), 0.0, 1.0)
    sigma = float(w.address_blur_nm())
    beta = float(w.image(mask, grid).background_ratio)
    ideal = np.asarray(huv.ghost_image(design, grid.pixel_nm, sigma, 0.0), dtype=float)
    image = np.asarray(huv.ghost_image(design, grid.pixel_nm, sigma, beta), dtype=float)
    # the engine's own image of the same mask is this closed form with this background
    gi = w.image(mask, grid)
    eng = np.asarray(gi.image.intensity, dtype=float).reshape(image.shape)
    eng_ideal = np.asarray(gi.ideal.intensity, dtype=float).reshape(image.shape)
    ny, nx = design.shape
    x = (np.arange(nx) + 0.5) * grid.pixel_nm / 1e3 - nx * grid.pixel_nm / 2e3        # µm, centred
    k = int(round(nx * grid.pixel_nm / pitch))                                       # the fundamental's FFT index

    def first_harmonic(row):
        f = np.fft.rfft(row)
        return 2 * abs(f[k]) / abs(f[0])

    vis_ideal, vis_image = first_harmonic(ideal[ny // 2]), first_harmonic(image[ny // 2])
    closed = 4 / math.pi * math.exp(-2 * math.pi ** 2 * sigma ** 2 / pitch ** 2)
    # --- physical asserts (the page's arithmetic check, and the background's effect) ---
    assert abs(mag - 9.5) < 1e-9 and abs(sigma - 1164.0) < 1e-6, (mag, sigma)
    assert abs(pitch - 4052.6) < 0.1, pitch
    assert set(np.unique(design)) <= {0.0, 1.0} and abs(design.mean() - 0.5) < 1e-12, "the grating is not half open"
    # the sampled image of the binary design matches the continuum closed form to 0.2 % on the 128-pixel grid (32 px
    # per period); the --fast grid has 16 px per period, whose pixel sampling of the edges moves it by about 0.6 %
    tol = 1.5e-2 if fast else 5e-3
    assert abs(closed - 0.25) < 5e-3 and abs(vis_ideal / closed - 1.0) < tol, (vis_ideal, closed, tol)
    # a uniform background adds β to every point and to the mean a = 0.5: the visibility falls by a/(a + β)
    assert abs(vis_image * (0.5 + beta) / 0.5 / vis_ideal - 1.0) < 1e-9, "the background must scale the visibility by a/(a + β)"
    assert round(vis_ideal, 2) == 0.25 and round(vis_image, 2) == 0.19 and round(beta, 2) == 0.16, (vis_ideal, vis_image, beta)
    assert np.allclose(eng, image, atol=1e-12) and np.allclose(eng_ideal, ideal, atol=1e-12), "writer.image ≠ ghost_image"
    assert abs(beta - 0.161) < 2e-3, beta
    return {"design": design, "ideal": ideal, "image": image, "x": x, "pitch": pitch, "sigma": sigma, "beta": beta,
            "vis_ideal": vis_ideal, "vis_image": vis_image, "closed": closed, "mag": mag,
            "extent": (x[0] - grid.pixel_nm / 2e3, x[-1] + grid.pixel_nm / 2e3,
                       -ny * grid.pixel_nm / 2e3, ny * grid.pixel_nm / 2e3)}


def image_draw(d, th: S.Theme):
    fig = plt.figure(figsize=(7.2, 4.6))
    top = fig.add_gridspec(1, 3, left=0.075, right=0.985, top=0.9, bottom=0.53, wspace=0.12)
    bot = fig.add_gridspec(1, 1, left=0.075, right=0.985, top=0.39, bottom=0.11)
    cmap = S.field_cmap()
    ext = d["extent"]
    panels = (("design", "(a) Mask at the sample"), ("ideal", "(b) Ghost image, β = 0"),
              ("image", f"(c) With background, β = {d['beta']:.2f}"))
    for i, (key, title) in enumerate(panels):
        ax = fig.add_subplot(top[0, i])
        ax.imshow(d[key], origin="lower", extent=ext, cmap=cmap, vmin=0.0, vmax=1.0, interpolation="nearest",
                  aspect="auto")
        S.image_axes(ax, th)
        ax.set_title(title, fontsize=S.BASE_PT)
        ax.set_xticks([-4, 0, 4])
        ax.set_yticks([-4, 0, 4] if i == 0 else [])
        ax.set_xlabel("x (µm)")
        if i == 0:
            ax.set_ylabel("y (µm)")
    ax = fig.add_subplot(bot[0, 0])
    S.style_axes(ax, th, grid="y")
    mid = d["design"].shape[0] // 2
    x = d["x"]
    ax.step(x, d["design"][mid], where="mid", color=th.muted, linewidth=S.HAIR_PT * 1.3, zorder=2)
    ax.plot(x, d["ideal"][mid], color=th.s(1), zorder=3)
    ax.plot(x, d["image"][mid], color=th.s(2), zorder=3, linestyle=(0, (4, 2)))
    ax.set_xlim(x[0], x[-1])
    ax.set_ylim(-0.02, 1.32)
    ax.set_yticks([0, 0.5, 1])
    ax.set_xlabel("x (µm)")
    ax.set_ylabel("relative dose")
    ax.legend([Line2D([], [], color=th.muted, linewidth=S.HAIR_PT * 1.3), Line2D([], [], color=th.s(1)),
               Line2D([], [], color=th.s(2), linestyle=(0, (4, 2)))],
              ["mask", f"ghost image: visibility {d['vis_ideal']:.2f}",
               f"with background: {d['vis_image']:.2f}"], loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.03))
    ax.text(0.995, -0.30, f"{d['pitch'] / 1e3:.2f} µm period, address blur $\\sigma_w$ = {d['sigma'] / 1e3:.3f} µm",
            transform=ax.transAxes, ha="right", va="top", color=th.muted, fontsize=S.SMALL_PT)
    return fig


register(FigureSpec(
    name="ghost-image",
    group=GROUP,
    compute=image_compute,
    draw=image_draw,
    alt="Three panels and a profile: the published experiment's half-open grating at the sample, 4.05 micrometre "
        "period; its ghost image blurred by the 1.164 micrometre address blur, visibility 0.25; the same image "
        "lifted by a uniform background of 0.16, visibility 0.19.",
    caption="<strong>The ghost image is the mask blurred by the address blur, then lifted by the background."
            "</strong> The published experiment's grating, 38.5 µm imaged 9.5 times onto the sample (4.05 µm), "
            "blurred by its 1.164 µm position correlation, keeps a first-harmonic visibility of 0.25, the closed "
            "form (4/π)·exp(−2π²σ²/p²); the unheralded electrons add a uniform background β = 0.16 of the clear-field "
            "signal, which lowers it to 0.19. "
            + _model("the experiment's geometry read as a ghost imager; an incoherent image, nothing was written"),
    pages=("processes/ghost-lithography.md",),
))


# ---------------------------------------------------------------------------
# 2c. The counted dose building up: A1, a multi-pass exposure through the public API
# ---------------------------------------------------------------------------

#: k counted passes of exactly one gate per clear address pixel each (an integer per-pass quota, so the error-
#: diffused quotas of simulate_counted_exposure are exact and add: k passes have the quota of one exposure at k
#: times the dose). With the membrane writer's gate statistics one gate is 5.56 µC/cm², so 18 passes are 100 µC/cm².
BUILD_PASSES = 18
BUILD_GATES_PER_PASS = 1
BUILD_SEED = 2026
#: Independent pass sets pooled for the statistics check in compute() (the first is the one drawn).
BUILD_CHECK_SETS = 16
BUILD_FRAME_MS = 350
BUILD_HOLD_MS = 3000


def _edge_displacements(dose: np.ndarray, expected: np.ndarray, x: np.ndarray, threshold: float) -> np.ndarray:
    """Every threshold crossing of every row near each noise-free crossing, minus that crossing (rows × edges)."""
    def crossings(row):
        s = row - threshold
        idx = np.nonzero(np.signbit(s[:-1]) != np.signbit(s[1:]))[0]
        return x[idx] + (x[idx + 1] - x[idx]) * s[idx] / (s[idx] - s[idx + 1])

    ref = crossings(expected[expected.shape[0] // 2])
    out = np.full((dose.shape[0], ref.size), np.nan)
    for i, row in enumerate(dose):
        xc = crossings(row)
        if xc.size:
            j = np.abs(xc[None, :] - ref[:, None]).argmin(axis=1)
            dx = xc[j] - ref
            out[i] = np.where(np.abs(dx) < 4.0, dx, np.nan)     # a crossing more than 4 nm off is a lost edge
    return out


def _ler3(disp: np.ndarray) -> float:
    """3σ edge roughness: rms displacement of every edge about its own mean, pooled."""
    centred = disp - np.nanmean(disp, axis=0, keepdims=True)
    return 3.0 * float(np.sqrt(np.nanmean(centred ** 2)))


def buildup_compute(fast: bool):
    huv = native()
    w = huv.HeraldedWriter.membrane_writer("addressed")
    mask = huv.MaskConfig.line_space(cd_nm=16.0, pitch_nm=32.0)
    n = 64 if fast else EXPOSE_GRID
    grid = mask.commensurate_grid(size=n, target_pixel_nm=1.0)
    design = np.clip(np.asarray(mask.rasterize_intensity(grid), dtype=float), 0.0, 1.0)
    a = float(design.mean())
    b = w.budget(a)
    gates = {"delivery_probability": b["delivery_probability"], "accidentals_per_gate": b["accidentals_per_gate"],
             "leakage_per_gate": b["leakage_per_gate"]}
    blur = float(w.address_blur_nm())
    common = dict(control="counted", resist_blur_nm=EXPOSE_BLUR, realizations=1)
    # the engine's electrons per nm² per µC/cm², read back from a probe rather than retyped
    per_uc = float(huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=1.0, seed=0,
                                                 **{**common, "control": "poisson"}).electrons_per_nm2)
    per_gate = b["delivery_probability"] + a * (b["accidentals_per_gate"] + b["leakage_per_gate"])
    d_pass = BUILD_GATES_PER_PASS * per_gate / (per_uc * grid.pixel_nm ** 2)
    k = 6 if fast else BUILD_PASSES
    # (0) the direct call is the writer's exposure, bit for bit, at the static figure's settings
    ref = w.expose(mask, grid, dose_uc_cm2=EXPOSE_DOSE, resist_blur_nm=EXPOSE_BLUR, realizations=1, seed=EXPOSE_SEED)
    direct = huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=EXPOSE_DOSE, seed=EXPOSE_SEED,
                                           **gates, **common)
    for key in ("expected_dose", "poisson_dose", "writer_dose"):
        assert np.array_equal(np.asarray(getattr(ref, key)), np.asarray(getattr(direct, key))), key
    # (1) k passes with independent seeds; the running sums
    sum_p = np.zeros_like(design)
    sum_c = np.zeros_like(design)
    expected = None
    frames = []
    for i in range(k):
        r = huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=d_pass, seed=BUILD_SEED + i,
                                          **gates, **common)
        gates_clear = r.electrons_per_pixel / per_gate
        assert abs(gates_clear - BUILD_GATES_PER_PASS) < 1e-9, gates_clear          # an integer quota: exact
        assert gates_clear * design[design > 1e-9].min() >= 0.5 and blur >= grid.pixel_nm  # the sampler's guards
        e = np.asarray(r.expected_dose, dtype=float)
        expected = e if expected is None else expected
        assert np.array_equal(e, expected)
        sum_p += np.asarray(r.poisson_dose, dtype=float)
        sum_c += np.asarray(r.writer_dose, dtype=float)
        frames.append((sum_p / (i + 1), sum_c / (i + 1)))
    ny, nx = design.shape
    xmin, xmax, ymin, ymax = r.extent_nm
    x = xmin + (np.arange(nx) + 0.5) * grid.pixel_nm
    threshold = float(r.threshold)
    doses = d_pass * np.arange(1, k + 1)
    ler_p = np.array([_ler3(_edge_displacements(p, expected, x, threshold)) for p, _ in frames])
    ler_c = np.array([_ler3(_edge_displacements(c, expected, x, threshold)) for _, c in frames])
    # closed forms at every accumulated dose
    cf_d = np.geomspace(d_pass * 0.8, d_pass * k * 1.15, 60)
    cf = np.array([[_dq(w, open_fraction=a, address_pixel_nm=grid.pixel_nm, dose_uc_cm2=float(v),
                        resist_blur_nm=EXPOSE_BLUR)[key] for key in ("ler_poisson_3sigma", "ler_writer_3sigma")]
                   for v in cf_d])
    cf_end = _dq(w, open_fraction=a, address_pixel_nm=grid.pixel_nm, dose_uc_cm2=float(doses[-1]),
                 resist_blur_nm=EXPOSE_BLUR)
    plateau = expected >= 0.98 * expected.max()
    fp, fc = frames[-1]
    ratio_pred = float(r.predicted_noise_ratio)
    # the sums have the statistics of one exposure at the accumulated dose: the plateau noise ratio of the summed
    # fields, pooled over the shown set and BUILD_CHECK_SETS - 1 more independent sets (one field's ratio scatters
    # by about ±0.09, the dose noise being correlated over the blur), against the closed form
    var_p = float(np.sum((fp - expected)[plateau] ** 2))
    var_c = float(np.sum((fc - expected)[plateau] ** 2))
    for s in range(1, 2 if fast else BUILD_CHECK_SETS):
        sp, sc = np.zeros_like(design), np.zeros_like(design)
        for i in range(k):
            rr = huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=d_pass,
                                               seed=BUILD_SEED + 1000 * s + i, **gates, **common)
            sp += np.asarray(rr.poisson_dose, dtype=float)
            sc += np.asarray(rr.writer_dose, dtype=float)
        var_p += float(np.sum((sp / k - expected)[plateau] ** 2))
        var_c += float(np.sum((sc / k - expected)[plateau] ** 2))
    # (2) the quota mechanism: lossless passes of one gate deliver exactly one electron per open pixel each
    lossless = 0.0
    d1 = 1.0 / (per_uc * grid.pixel_nm ** 2)
    for i in range(3):
        q = huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=d1, seed=BUILD_SEED + 100 + i,
                                          delivery_probability=1.0, **common)
        lossless += float(np.asarray(q.writer_dose).sum()) * q.electrons_per_pixel
    # --- physical asserts ---
    assert abs(lossless - 3 * design.sum()) < 1e-6 * design.sum(), (lossless, design.sum())   # no pixel over quota
    assert abs(ratio_pred - 0.7226) < 2e-4, ratio_pred
    assert abs(d_pass - 5.560) < 0.005, d_pass
    if not fast:
        assert abs(doses[-1] - 100.0) < 0.2, doses[-1]
        mean_clear = expected[plateau].mean()
        for f in (fp, fc):   # the summed dose matches the accumulated dose within sampling
            assert abs(f[plateau].mean() / mean_clear - 1.0) < 0.01, f[plateau].mean() / mean_clear
        # against one exposure at the accumulated dose, sampled by the same engine (its own pooled ratio lies a few
        # per cent above the continuum closed form at an address blur of 1.44 pixels), and against the closed form
        single = huv.simulate_counted_exposure(design, grid.pixel_nm, blur, dose_uc_cm2=float(doses[-1]),
                                               seed=BUILD_SEED + 99, **gates,
                                               **{**common, "realizations": BUILD_CHECK_SETS})
        ratio_single = float(single.measured_noise_ratio)
        assert abs((var_c / var_p) / ratio_single - 1.0) < 0.15, (var_c / var_p, ratio_single)
        assert abs((var_c / var_p) / ratio_pred - 1.0) < 0.25, (var_c / var_p, ratio_pred)
        assert abs(ler_p[-1] / cf_end["ler_poisson_3sigma"] - 1.0) < 0.25, (ler_p[-1], cf_end)
        assert abs(ler_c[-1] / cf_end["ler_writer_3sigma"] - 1.0) < 0.25, (ler_c[-1], cf_end)
        assert ler_c[-1] < ler_p[-1], "counting did not reduce the sampled roughness"
    return {"frames": frames, "expected": expected, "extent": (xmin, xmax, ymin, ymax), "doses": doses,
            "d_pass": d_pass, "k": k, "ler_p": ler_p, "ler_c": ler_c, "cf_d": cf_d, "cf": cf,
            "threshold": threshold, "ratio_pred": ratio_pred, "ratio_meas": var_c / var_p, "blur": blur,
            "fano": float(w.budget(a)["fano_factor"]), "gates_total": BUILD_GATES_PER_PASS * k}


def buildup_draw(d, th: S.Theme):
    cmap = S.field_cmap()
    ext = d["extent"]
    k = d["k"]
    figs = []
    plt.rcParams["figure.max_open_warning"] = 0
    d_max = float(d["doses"][-1])
    for n in range(1, k + 1):
        fp, fc = d["frames"][n - 1]
        fig = plt.figure(figsize=(S.ANIM_WIDTH_PX / S.LOGICAL_DPI, 4.5))
        gs = fig.add_gridspec(1, 3, left=0.06, right=0.99, top=0.80, bottom=0.15, wspace=0.2,
                              width_ratios=[1.0, 1.0, 1.0])
        fig.text(0.06, 0.975, "16 nm lines, 32 nm pitch · assumed addressed membrane writer · one seeded field per pass",
                 ha="left", va="top", color=th.ink, fontsize=S.BASE_PT)
        fig.text(0.06, 0.915, "brightness: dose so far ÷ clear-field dose so far (0 to 1.4) · printed edge at ½",
                 ha="left", va="top", color=th.ink2, fontsize=S.SMALL_PT)
        for j, (field, title, ler, bar) in enumerate((
                (fp, "Poisson", d["ler_p"][n - 1], f"dose so far {d['doses'][n - 1]:.1f} µC/cm²"),
                (fc, "Counted", d["ler_c"][n - 1], f"quota so far {n} of {d['gates_total']} gates/pixel"))):
            ax = fig.add_subplot(gs[0, j])
            ax.imshow(field, origin="lower", extent=ext, cmap=cmap, vmin=0.0, vmax=1.4, interpolation="nearest")
            ax.contour(field, levels=[d["threshold"]], extent=ext, origin="lower", colors=[th.s(4)],
                       linewidths=S.HAIR_PT * 1.1)
            S.image_axes(ax, th)
            ax.set_xticks([-50, 0, 50])
            ax.set_yticks([-50, 0, 50] if j == 0 else [])
            ax.tick_params(labelsize=S.SMALL_PT)
            ax.set_title(f"{title}: 3σ edge {ler:.2f} nm", fontsize=S.BASE_PT, pad=13, color=th.ink)
            # the progress bar, just above the panel, in the series colour of the right-hand plot
            pb = ax.inset_axes([0.0, 1.012, 1.0, 0.03])
            pb.set_xlim(0, 1)
            pb.set_ylim(0, 1)
            pb.axis("off")
            pb.add_patch(Rectangle((0, 0), 1, 1, facecolor=th.band, edgecolor="none"))
            pb.add_patch(Rectangle((0, 0), n / k, 1, facecolor=th.s(1 + j), edgecolor="none"))
            ax.text(0.0, -0.13, bar, transform=ax.transAxes, ha="left", va="top", color=th.ink2,
                    fontsize=S.SMALL_PT)
        # the running roughness against the accumulated dose, closed forms behind
        bx = fig.add_subplot(gs[0, 2])
        S.style_axes(bx, th, grid="y")
        bx.plot(d["cf_d"], d["cf"][:, 0], color=S.mix(th.s(1), th.surface, 0.5), linewidth=S.HAIR_PT * 1.5, zorder=2)
        bx.plot(d["cf_d"], d["cf"][:, 1], color=S.mix(th.s(2), th.surface, 0.5), linewidth=S.HAIR_PT * 1.5, zorder=2)
        for key, col in (("ler_p", th.s(1)), ("ler_c", th.s(2))):
            bx.plot(d["doses"][:n], d[key][:n], color=col, linewidth=S.LINE_PT * 0.6, zorder=3)
            bx.plot(d["doses"][n - 1:n], d[key][n - 1:n], color=col, marker="o", markersize=4.5,
                    markeredgecolor=th.surface, markeredgewidth=1.0, zorder=4, linestyle="none")
        bx.set_xlim(0, d_max * 1.04)
        bx.set_ylim(0, 3.4)
        bx.set_xticks([0, 25, 50, 75, 100])
        bx.set_yticks([0, 1, 2, 3])
        bx.tick_params(labelsize=S.SMALL_PT)
        bx.set_xlabel("dose so far (µC/cm²)", fontsize=S.SMALL_PT, labelpad=2)
        bx.set_title("3σ edge roughness (nm)", fontsize=S.BASE_PT, pad=13, color=th.ink)
        bx.legend([Line2D([], [], color=th.s(1)), Line2D([], [], color=th.s(2)),
                   Line2D([], [], color=th.muted, linewidth=S.HAIR_PT * 1.5)],
                  ["Poisson, sampled", "counted, sampled", "closed forms"], loc="upper right", fontsize=S.SMALL_PT)
        bx.text(0.97, 0.60, f"pass {n} of {k}", transform=bx.transAxes, ha="right", va="top", color=th.ink2,
                fontsize=S.SMALL_PT)
        figs.append(fig)
    return figs


register(FigureSpec(
    name="ghost-counted-buildup",
    group=GROUP,
    compute=buildup_compute,
    draw=buildup_draw,
    alt="Animation: the dose of 16 nm lines builds up over 18 passes to 100 microcoulombs per square centimetre, "
        "Poisson left, counted right, the printed edges settling as the noise falls; beside them the 3-sigma edge "
        "roughness falls with dose, the counted curve below the Poisson one.",
    caption="<strong>Watch the noise settle: in closed form, the counted roughness is below the Poisson one at every dose."
            "</strong> 16 nm lines from the assumed addressed membrane writer (no such writer exists), delivered in "
            "18 counted passes of one gate per address pixel, each seeded independently, so every frame has the "
            "statistics of one exposure at the dose so far, up to 100 µC/cm² (the static figure uses 20). The "
            "closed-form variance ratio 0.72 is a best case: the count fixes the number of primary electrons, not "
            "the energy each deposits. "
            + _model("assumed design point; one seeded realization per pass"),
    pages=("processes/ghost-lithography.md",),
    subdir="anim",
    fmt="apng",
    still_frame=BUILD_PASSES - 1,
    extra={"duration_ms": [BUILD_FRAME_MS] * (BUILD_PASSES - 1) + [BUILD_HOLD_MS]},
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
    # two rows at the page column (D3); (a)'s legend sits between them
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(7.2, 10.2), gridspec_kw={"hspace": 0.62})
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
            "</strong> (a) Closed-form dose-noise variance of a counted exposure over Poisson for a lossless channel "
            "and the two assumed design points, with seeded Monte Carlo markers where the sampler is valid; (b) 3σ "
            "edge roughness against dose, Poisson (pale) and counted. Counting fixes primaries, not deposited energy: "
            "with a deposit CV² = 5 the membrane's ratio 0.72 becomes 0.95 (dotted), and its gain of 1.4 times the "
            "dose (1.6 for the probe) shrinks to 1.05. "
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
            "is a rate of the counting budget, as a current, for two assumed design points (no such writer exists), "
            "with the time a 300 mm wafer's charge takes at 100 µC/cm² (× 2.58 for the addressed writer's "
            "slowest-pixel wait). Hollow dashed bars are references, not model output: an ungated 1 nA probe and a "
            "multi-beam mask writer's published total of up to 1 µA, both D·A/I. "
            + _model("assumed design points; charge over current, no other overheads"),
    pages=("processes/ghost-lithography.md",),
))
