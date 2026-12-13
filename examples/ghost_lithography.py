#!/usr/bin/env python3
"""
Example: heralded electron–photon ghost lithography  [🧪 Theoretical]

A fast electron that crosses a thin membrane occasionally emits one photon, and
the two leave correlated in number, position and transverse momentum. In 2026
such pairs were shown to be entangled in a transmission electron microscope and
were used for ghost imaging: the photon passed a mask, and the image of the mask
appeared among the coincident electrons, which never met it:

    A. Preimesberger, S. Bogdanov, I. C. Bicket, P. Rembold, P. Haslinger,
    "Experimental demonstration of electron–photon entanglement",
    Nature Physics (2026), doi:10.1038/s41567-026-03506-x.

This script asks what those pairs would do in an electron-beam WRITER, where the
detected photon (the herald) opens a gate for its partner electron:

1. the published experiment read as a ghost imager (witness, rates, visibility);
2. the counting budgets of three assumed writers, side by side;
3. a Monte Carlo exposure of 16 nm lines on a 32 nm pitch, Poisson against counted;
4. the write time of a 300 mm wafer.

Model status: 🧪 Theoretical (see docs/capability-matrix.md) — a research
projection, not an engineering prediction. No heralded electron writer exists:
the experiment post-selected coincidences in software and imaged; it did not
gate a beam and did not expose a resist. The "resist" here is a threshold on the
Gaussian-blurred density of counted electrons (no scattering, proximity effect,
resist chemistry or development). The Poisson roughness is the primary shot-noise
floor; the counted-versus-Poisson ratio counts primaries only and is a best case
(a random energy deposit per primary dilutes it: energy_deposition_noise_ratio).

Every number printed is tagged with where it comes from:

    [published]  a value the article reports
    [derived]    a ratio computed from the article's numbers (not stated in it)
    [assumed]    a design point: a parameter set nobody has built
    [model]      computed by the simulator from the inputs named beside it

Run:  python examples/ghost_lithography.py
      (writes ghost_lithography.png to the current directory if matplotlib is installed)
"""

import numpy as np

import highuvlith as huv

DOSE_UC_CM2 = 100.0
RESIST_BLUR_NM = 3.0
OPEN_FRACTION = 0.5  # lines and spaces of equal width
RULE = "-" * 78


def row(label, value, tag):
    print(f"  {label:<44}{value:<19}{tag}")


def experiment():
    """The 2026 TU Wien experiment as a ghost imager."""
    print("1. The published experiment as a ghost imager")
    print(RULE)
    writer = huv.HeraldedWriter.tu_wien_2026()
    source = writer.source
    witness = source.witness()
    beam = f"{source.electron_energy_kev:g} keV, {source.beam_current_pa:g} pA"
    row("electron beam", beam, "[published]")
    row(
        "position correlation Δx₋",
        f"{witness['position_correlation_nm']:g} nm",
        "[published, upper bound]",
    )
    row(
        "momentum correlation Δk₊",
        f"{witness['momentum_correlation_per_um']:g} rad/µm",
        "[published, upper bound]",
    )
    row(
        "witness Δx₋²·Δk₊²  (separable states ≥ 1)",
        f"{witness['variance_product']:.3f}",
        "[model: their product; published ≤ 0.321 ± 0.027]",
    )
    row(
        "entangled / steering by the widths alone",
        f"{witness['entangled']} / {witness['steering']}",
        "[model]",
    )
    row(
        "detected photons per electron",
        f"{source.pair_probability:.1e}",
        "[derived: ~20 counts/s behind the grating, 10 pA]",
    )
    row(
        "partner electrons per detected photon",
        f"{writer.channel.electron_transmission:g}",
        "[derived: ~7 of ~20 per second]",
    )

    # The grating passes half of the photons: acceptance 0.5.
    budget = writer.budget(OPEN_FRACTION)
    row(
        "coincidences behind the grating",
        f"{budget['signal_rate_hz']:.2f} /s",
        "[model from the two ratios; published: about 7 /s]",
    )
    row(
        "false coincidences",
        f"{budget['accidental_rate_hz']:.2f} /s",
        f"[model: {budget['gate_rate_hz']:.0f} windows/s × "
        f"{budget['accidentals_per_gate']:.3f} electrons; published: 2.5–3.5 /s]",
    )
    row(
        "Fano factor of the coincidence count",
        f"{budget['fano_factor']:.3f}",
        "[model: 130 dark counts per 20 heralds]",
    )

    # The 38.5 µm grating, imaged 9.5× onto the sample: a 4.05 µm period there.
    period_nm = 38_500.0 / writer.optics.photon_magnification
    per_period = 64
    one_row = (np.arange(4 * per_period) % per_period < per_period // 2).astype(float)
    design = np.tile(one_row, (4, 1))
    image = huv.ghost_image(design, period_nm / per_period, writer.address_blur_nm())
    visibility = (image.max() - image.min()) / (image.max() + image.min())
    row(
        f"ghost-image visibility, {period_nm / 1e3:.4f} µm period",
        f"{visibility:.3f}",
        "[model: Gaussian correlation; none published]",
    )
    print()


def budgets():
    """Counting budgets of the three assumed writers."""
    print("2. Counting budgets of three ASSUMED writers (no such machine exists)")
    print(RULE)
    writers = {
        "membrane, mask + bucket detector": huv.HeraldedWriter.membrane_writer("mask_bucket"),
        "membrane, addressed": huv.HeraldedWriter.membrane_writer("addressed"),
        "photonic chip, scanned probe": huv.HeraldedWriter.chip_probe(),
    }
    head = ("design point [assumed]", "beam", "delivered", "Fano", "dose noise", "Poisson", "time per")
    unit = ("", "(pA)", "(pA)", "factor", "/ Poisson", "equiv.", "µm² (s)")
    for cells in (head, unit):
        print("  {:<33}{:>6}{:>11}{:>8}{:>11}{:>9}{:>10}".format(*cells))
    for name, writer in writers.items():
        budget = writer.budget(OPEN_FRACTION)
        derived = {
            name: value
            for name, value, _unit, _note in writer.derived_quantities(
                open_fraction=OPEN_FRACTION,
                address_pixel_nm=1.0,
                dose_uc_cm2=DOSE_UC_CM2,
                resist_blur_nm=RESIST_BLUR_NM,
            )
        }
        equivalent = derived["equivalent_poisson_dose"] / DOSE_UC_CM2
        print(
            f"  {name:<33}{writer.source.beam_current_pa:>6g}"
            f"{budget['delivered_current_pa']:>11.4g}{budget['fano_factor']:>8.3f}"
            f"{derived['noise_variance_ratio']:>11.3f}{equivalent:>8.2f}×"
            f"{derived['time_per_um2']:>10.3g}"
        )
    print(
        f"  [model] for a half-open pattern at {DOSE_UC_CM2:g} µC/cm², 1 nm address pixel, "
        f"{RESIST_BLUR_NM:g} nm resist\n"
        "  blur. 'Poisson equiv.' is the dose a Poisson exposure needs for the same dose noise,\n"
        "  per unit dose: at these design points counting is worth less than a factor of two in\n"
        "  dose, and that is the best case (identical energy deposits per primary; with a\n"
        f"  deposit CV² of 5 the addressed writer's ratio becomes "
        f"{huv.energy_deposition_noise_ratio(writers['membrane, addressed'].derived_quantity('noise_variance_ratio'), 5.0):.2f}).\n"
        "  The Fano factor is that of the gate count: behind a bucket detector the dose per pixel\n"
        "  stays Poisson. The addressed writer's time includes the wait for its slowest pixel."
    )
    print()
    return writers


def exposure():
    """Poisson against counted exposure of 16 nm lines on a 32 nm pitch."""
    print("3. Monte Carlo exposure, 16 nm lines / 32 nm pitch, addressed membrane writer")
    print(RULE)
    result = huv.simulate_ghost_lithography(
        16.0,
        32.0,
        preset="membrane",
        dose_uc_cm2=DOSE_UC_CM2,
        resist_blur_nm=RESIST_BLUR_NM,
        realizations=64,
    )
    e = result.exposure
    row(
        "address blur at the wafer",
        f"{result.image.address_blur_nm:.2f} nm",
        "[model from the assumed column]",
    )
    row("clear-field dose", f"{e.electrons_per_nm2:.2f} electrons/nm²", f"[{DOSE_UC_CM2:g} µC/cm²]")
    row("", "Monte Carlo", "closed form")
    row(
        "LER 3σ, Poisson exposure",
        f"{result.ler_poisson_3sigma_nm:.3f} nm",
        f"{result.derived['ler_poisson_3sigma']:.3f} nm",
    )
    row(
        "LER 3σ, counted exposure",
        f"{result.ler_writer_3sigma_nm:.3f} nm",
        f"{result.derived['ler_writer_3sigma']:.3f} nm",
    )
    row(
        "dose-noise variance, counted / Poisson",
        f"{e.measured_noise_ratio:.3f}",
        f"{e.predicted_noise_ratio:.3f}",
    )
    print(
        f"  [model] {e.writer['rows_measured']} edge rows in {result.config['realizations']} "
        f"fields, seed {result.config['seed']}; Fano factor {result.fano_factor:.3f}. "
        "Counting helps\n  only on length scales longer than the address blur; no scattering, "
        "resist chemistry\n  or development."
    )
    print()
    return result


def write_time(writers):
    """Write time of a 300 mm wafer: dose × area / the current delivered with
    every herald accepted (the writer's full current), × the wait for the
    slowest pixel of an addressed field."""
    print(f"4. Reality check: a 300 mm wafer at {DOSE_UC_CM2:g} µC/cm² (no overheads)")
    print(RULE)
    rows = {"experiment's coincidences as a writer": huv.HeraldedWriter.tu_wien_2026(), **writers}
    del rows["membrane, mask + bucket detector"]  # its charge over current: the addressed budget
    charge_c = DOSE_UC_CM2 * 1e-6 * np.pi * 15.0**2
    wafer_per_hour_pa = charge_c / 3600.0 * 1e12
    for name, writer in rows.items():
        years = writer.derived_quantity("wafer_time_years", dose_uc_cm2=DOSE_UC_CM2)
        published = writer == huv.HeraldedWriter.tu_wien_2026()
        tag = "the experiment's rates" if published else "assumed design point"
        row(name, f"{years:.3g} years", f"[model from {tag}]")
        row("", f"{years * 3.15576e7 / 3600.0:.1e} ×", "short of one wafer per hour")
    print(
        f"  One wafer per hour needs {charge_c * 1e3:.1f} mC in 3600 s: "
        f"{wafer_per_hour_pa * 1e-6:.1f} µA delivered to the resist."
    )
    print()


def main():
    print("=== Heralded electron–photon ghost lithography [🧪 Theoretical] ===")
    print("Pair physics and ghost imaging: demonstrated (Preimesberger et al., Nature Physics")
    print("2026, doi:10.1038/s41567-026-03506-x). A writer built on them: does not exist.")
    print("Tags: [published] reported in the article · [derived] ratio computed from its numbers")
    print("      [assumed] design point nobody has built · [model] computed by the simulator")
    print()
    experiment()
    writers = budgets()
    result = exposure()
    write_time(writers)

    try:
        import matplotlib

        matplotlib.use("Agg")
        from highuvlith import viz
    except ImportError:
        print("matplotlib not available - skipping the figure")
    else:
        fig = viz.plot_ghost_lithography(result)
        fig.savefig("ghost_lithography.png", dpi=150)
        print("Saved: ghost_lithography.png")


if __name__ == "__main__":
    main()
