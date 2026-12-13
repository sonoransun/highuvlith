"""Heralded electron–photon ghost lithography visualization (🧪 research module).

One figure for a :func:`highuvlith.simulate_ghost_lithography` result: the
ghost image and one realization each of the Poisson and the writer exposure
on a shared dose scale, with the print contours and the headline numbers.
Every number is read from the result; nothing is recomputed here.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import numpy as np

from highuvlith.viz.style import (
    categorical,
    ink,
    resolve_theme,
    sequential_cmap,
    style_axes,
    style_colorbar,
    use_theme,
)

if TYPE_CHECKING:
    from highuvlith.api import GhostLithographyResult

#: Architecture tag -> words for the figure title.
_ARCHITECTURES = {
    "mask_bucket": "mask and bucket detector",
    "addressed": "addressed writer",
    "scanned_probe": "scanned probe",
}


def _nm(value: float) -> str:
    """A roughness in nm, or "n/a" when no edge was measured."""
    return "n/a" if math.isnan(value) else f"{value:.2f} nm"


def _ratio(value: float) -> str:
    """A variance ratio, or "n/a" when the design has no clear-field plateau."""
    return "n/a" if math.isnan(value) else f"{value:.2f}"


def plot_ghost_lithography(
    result: GhostLithographyResult,
    *,
    fig: Any = None,
    theme: str | None = None,
) -> Any:
    """Ghost image, Poisson exposure and writer exposure side by side.

    Three panels on one dose scale (delivered electron dose relative to the
    clear field; not an optical intensity): the ghost image of the mask, then
    one Monte Carlo realization of the Poisson reference exposure and one of
    the exposure under the writer's dose control, both after the resist blur.
    The solid contour is where a realization crosses the print threshold; the
    dashed contour is the same crossing of the noise-free dose, so the gap
    between the two is what shot noise adds. The lines under the panels give
    the Fano factor of the counting budget, the 3σ line-edge roughness of
    both exposures and the dose-noise variance ratio, pooled over all rows
    and realizations (the panels show the last realization only).

    🧪 Theoretical: no heralded electron writer exists, and each electron is
    one counted quantum in a Gaussian blur (no scattering, resist chemistry
    or development). ``result`` is the ``GhostLithographyResult`` of
    :func:`highuvlith.simulate_ghost_lithography`. Returns the Figure.
    """
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    th = resolve_theme(theme)
    exposure = result.exposure
    ghost = result.image.image
    threshold = float(exposure.threshold)
    expected = np.asarray(exposure.expected_dose)
    # "counted" (broad beam) and "counted_probe" (scanned probe) are both a
    # quota of gates per address pixel.
    counted = exposure.dose_control != "poisson"
    control = "counted" if counted else "Poisson"
    extent = tuple(exposure.extent_nm)
    panels = (
        ("Ghost image", np.asarray(ghost.intensity), tuple(ghost.extent_nm), False),
        ("Poisson reference, one field", np.asarray(exposure.poisson_dose), extent, True),
        (f"Writer ({control} dose), one field", np.asarray(exposure.writer_dose), extent, True),
    )
    vmax = max(1.0, *(float(data.max()) for _, data, _, _ in panels))
    ny, nx = expected.shape
    x = extent[0] + (np.arange(nx) + 0.5) * (extent[1] - extent[0]) / nx
    y = extent[2] + (np.arange(ny) + 0.5) * (extent[3] - extent[2]) / ny

    def crosses(data: np.ndarray) -> bool:
        return min(data.shape) > 1 and float(data.min()) < threshold < float(data.max())

    with use_theme(th):
        if fig is None:
            fig = plt.figure(figsize=(10.6, 4.7))
        axes = np.atleast_1d(fig.subplots(1, 3, sharex=True, sharey=True))
        fig.subplots_adjust(left=0.065, right=0.905, top=0.84, bottom=0.27, wspace=0.07)
        edge, reference = categorical(1, th), ink("secondary", th)
        image = None
        for ax, (title, data, panel_extent, noisy) in zip(axes, panels):
            image = ax.imshow(
                data,
                extent=panel_extent,
                origin="lower",
                cmap=sequential_cmap(th),
                vmin=0.0,
                vmax=vmax,
                aspect="equal",
                interpolation="nearest",
            )
            if crosses(expected):
                ax.contour(
                    x, y, expected, levels=[threshold], colors=[reference],
                    linewidths=1.0, linestyles="--",
                )
            if noisy and crosses(data):
                ax.contour(x, y, data, levels=[threshold], colors=[edge], linewidths=1.3)
            ax.set_title(title, fontsize=10)
            ax.set_xlabel("x (nm)")
            style_axes(ax, th)
            ax.grid(False)
        axes[0].set_ylabel("y (nm)")
        colorbar = fig.colorbar(
            image,
            cax=axes[-1].inset_axes([1.05, 0.0, 0.05, 1.0]),
            label="Dose (clear field = 1)",
        )
        style_colorbar(colorbar, th)

        fig.legend(
            handles=[
                Line2D([], [], color=edge, linewidth=1.3, label=f"print contour (dose = {threshold:g})"),
                Line2D(
                    [], [], color=reference, linewidth=1.0, linestyle="--",
                    label="the same without shot noise",
                ),
            ],
            loc="lower left",
            bbox_to_anchor=(0.055, 0.115),
            ncols=2,
            handlelength=2.4,
            columnspacing=2.0,
        )
        config = getattr(result, "config", None) or {}
        poisson_ler = float(exposure.poisson["ler_3sigma_nm"])
        writer_ler = float(exposure.writer["ler_3sigma_nm"])
        # Behind a bucket detector only the field total is counted: the
        # budget's Fano factor does not describe the dose per pixel.
        fano = (
            f"Fano factor {result.fano_factor:.3f} (Poisson = 1)"
            if counted
            else f"Fano factor {result.fano_factor:.3f} for the field total only (per pixel: Poisson)"
        )
        fig.text(
            0.065,
            0.085,
            f"{fano}   ·   LER 3σ: Poisson {_nm(poisson_ler)}, writer {_nm(writer_ler)}   ·   "
            f"dose-noise variance ratio {_ratio(exposure.measured_noise_ratio)} "
            f"(closed form {_ratio(exposure.predicted_noise_ratio)})",
            ha="left",
            va="center",
            fontsize=9,
            color=ink("primary", th),
        )
        fields = config.get("realizations")
        pooled = "all fields" if fields is None else f"all {fields} fields"
        fig.text(
            0.065,
            0.035,
            f"Numbers are pooled over {pooled}. Theoretical model, no such writer exists: "
            "counted electrons in a Gaussian blur; no scattering, resist chemistry or development.",
            ha="left",
            va="center",
            fontsize=8,
            color=ink("muted", th),
        )
        pattern = (
            f", {config['cd_nm']:g} nm lines on a {config['pitch_nm']:g} nm pitch "
            f"at {config['dose_uc_cm2']:g} µC/cm²"
            if {"cd_nm", "pitch_nm", "dose_uc_cm2"} <= config.keys()
            else ""
        )
        architecture = _ARCHITECTURES.get(result.writer.architecture, result.writer.architecture)
        fig.suptitle(
            f"Heralded ghost lithography: {architecture}{pattern}",
            color=ink("primary", th),
            fontsize=11,
        )
    return fig
