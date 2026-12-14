---
description: "The simulator section: the Rust engine stage by stage, the canonical run on every front end, and the wings (sources, processes, optimization and research)."
---

# Simulator

<p class="huv-lead">This section walks the engine stage by stage — source, optics, mask, aerial image, film, resist, metrics — and grades each stage from the capability matrix. Imaging from source to aerial image is ✅ Implemented for a thin mask, except flare and the EUV scanner pupil (🔶) and scalar imaging above NA ≈ 0.8, where vector mode applies; the resist stage is 🔶 Simplified, and the strip below grades each stage.</p>

<figure markdown="span">

<picture><source media="(max-width: 600px)" srcset="../assets/images/diagrams/pipeline-stages-narrow-light.svg"><img class="huv-no-zoom" src="../assets/images/diagrams/pipeline-stages-light.svg#gh-light-mode-only" alt="Seven stage boxes in a row, Source to Metrics, each with its grade chip, and three dashed bypass arrows for LIGA, interference and Talbot curving under the row into the film and resist stages."></picture>
<picture><source media="(max-width: 600px)" srcset="../assets/images/diagrams/pipeline-stages-narrow-dark.svg"><img class="huv-no-zoom" src="../assets/images/diagrams/pipeline-stages-dark.svg#gh-dark-mode-only" alt="Seven stage boxes in a row, Source to Metrics, each with its grade chip, and three dashed bypass arrows for LIGA, interference and Talbot curving under the row into the film and resist stages."></picture>

<figcaption><strong>Every simulation runs the same seven stages.</strong> Chips are the stage grades from the capability matrix; the bypass paths skip projection optics. <em>Chips copied from the matrix.</em></figcaption>
</figure>

**Stage by stage:** [Source](../sources/index.md) · [Optics](../optics.md) · [Mask](../masks.md) · [Image](../pipeline.md#stage-4--aerial-image) · [Film](../processes/thin-film.md) · [Resist](../processes/resist-models.md) · [Metrics](../metrics-and-process-window.md) · bypasses: [LIGA](../processes/liga-deep-xray.md) · [Interference](../processes/interference-volumetric.md) · [Talbot](../processes/talbot.md) · outside the chain (theoretical): [Heralded ghost lithography](../processes/ghost-lithography.md)

## Start here

<!-- huv-table: stack -->

| I want to … | Go to | Grade of what you will use |
|---|---|---|
| Print my first aerial image in five lines of Python | [Getting started](../getting-started.md) | ✅ Implemented |
| See one image built, from pupil fill to developed resist | [From photon to pattern](../pipeline.md#from-photon-to-pattern) | ✅ Implemented (🔶 resist stages) |
| Understand what the engine computes at each stage | [Simulation pipeline](../pipeline.md) | ✅ Implemented |
| Pick an optic — dry, immersion, EUV, Schwarzschild, zone plate | [Optical systems](../optics.md) | ✅ Implemented (🔶 EUV projection) |
| Image at high NA (polarization shows from NA ≈ 0.7) or inside a resist | [Vector imaging](../vector-imaging.md) | ✅ Implemented |
| Draw a mask and get its exact spectrum | [Masks](../masks.md) | ✅ Implemented (🔶 mask model) |
| Measure CD, NILS and a process window | [Metrics & process window](../metrics-and-process-window.md) | 🔶 Simplified (✅ CD / ILS / NILS / MEEF metrics) |
| Look up n, k, δ, β or a Mo/Si mirror | [Materials](../materials.md) | 🔶 Simplified (✅ CXRO/Henke constants, NIST attenuation, multilayer mirrors) |
| Expose a resist in depth and develop it | [Processes](../processes/index.md) | 🔶 Simplified |
| Choose a light source and see what is live in its model | [Sources](../sources/index.md) | ✅ Implemented (per family) |
| Correct a mask with OPC or ILT | [Optimization & research](../research-modules.md#optimization) | ✅ Implemented |
| Try SRAF, multiple patterning or stochastics | [Optimization & research](../research-modules.md#patterning) | 🔶 Simplified (✅ photon shot noise) |
| See where the physics lives in the code | [Architecture](../architecture.md) | ✅ Implemented |

<a id="reading-order"></a>
Read top to bottom, the rows are a reading order: the pipeline first, then the optics, mask and
metrics stages, and the architecture last. Every grade is copied from the
[capability matrix](../capability-matrix.md); a page's own **Status** line is the authority for
that page.

## The canonical run

One case threads this whole section: **65 nm lines on a 180 nm pitch, F₂ 157.63 nm, NA 0.75, σ 0.7** — the contents of `examples/sim.toml`. It is F₂ at 157.63 nm because highuvlith began as a 157 nm simulator ([the 157 nm detour](../history/157nm-detour.md)); the same engine at 193 nm immersion and 13.5 nm EUV is in [README examples 2–3](../../README.md#quick-start). Below, [Python](../python-api.md), the [CLI](../cli.md), its [TOML file](../configuration.md) and the [GUI](../gui.md) run it, and `tests/docs/test_rosetta.py` asserts that the Python numbers equal the CLI transcript on the CLI page. The [notebooks](../getting-started.md#notebooks) run the same engine on their own cases.

<div class="huv-physics huv-physics--single" markdown>

<figure markdown="span">

![The canonical first run drawn: a two-period aerial image of 65 nm lines on a 180 nm pitch at 157.63 nm, NA 0.75, and its cross-section with the 0.3 threshold, a 41.2 nm printed line, contrast 0.454 and NILS 0.65.](../assets/images/sim/start-first-image-light.png#gh-light-mode-only)
![The canonical first run drawn: a two-period aerial image of 65 nm lines on a 180 nm pitch at 157.63 nm, NA 0.75, and its cross-section with the 0.3 threshold, a 41.2 nm printed line, contrast 0.454 and NILS 0.65.](../assets/images/sim/start-first-image-dark.png#gh-dark-mode-only)

<figcaption><strong>Your first image: the numbers the examples below print, drawn.</strong> 65 nm lines at 180 nm pitch, F<sub>2</sub> 157.63 nm, NA 0.75, σ 0.7 — the same run as <code>examples/sim.toml</code>; contrast, NILS and the printed CD at the 0.3 threshold are computed at figure time by the same call. <em>Model: Hopkins imaging (factorized TCC/SOCS) ✅; thin mask, 2 % uniform flare, no resist.</em></figcaption>
</figure>

</div>

<div class="huv-rosetta" markdown>

**Python**

<!-- verify-example -->
```python
import highuvlith as huv

result = huv.simulate_line_space(65.0, 180.0, na=0.75)
print(f"Contrast: {result.contrast:.3f}, NILS: {result.nils:.2f}, CD: {result.cd_nm:.1f} nm")
```

???+ success "Output"

    ```text
    Contrast: 0.454, NILS: 0.65, CD: 41.2 nm
    ```

**CLI**

```bash
highuvlith simulate --config examples/sim.toml --output aerial.png
# Results:
#   Contrast:  0.4545
#   Printed CD (dark feature at I = 0.3000): 41.20 nm
#   NILS:      0.654
```

**TOML**

```toml
# examples/sim.toml — no `type` in [source]: the legacy F2 excimer source
[source]
wavelength_nm = 157.63
sigma = 0.7
bandwidth_pm = 1.1

[optics]
na = 0.75
flare_fraction = 0.02

[mask]
cd_nm = 65.0
pitch_nm = 180.0

[grid]
size     = 256    # the CLI snaps the pixel to 0.703 nm so the field holds one pitch
pixel_nm = 1.0

[process]
dose_mj_cm2 = 30.0
focus_nm = 0.0
```

**GUI**

```text
cargo run --release -p highuvlith-gui -- --preset f2 --cd 65 --pitch 180
```

</div>

The Python wrapper and the CLI both snap the 256-pixel grid to a commensurate 0.703 nm pixel (one pitch per field), keep 9 SOCS kernels capturing the whole TCC trace from 1 176 source points, and apply the preset's 2 % flare — which is why the four front ends agree to the printed digits. The [pipeline page](../pipeline.md) shows how this one image is built from source points, mask orders and kernels.

## The wings

The imaging chain above is the trunk. Two wings hang off it — sources and processes — and a third holds optimization and research.

<div class="grid cards huv-cards" markdown>

-   **[Sources](../sources/index.md)** · 14 families

    ---

    Excimer and lamp lines, plasma EUV, accelerator concepts, table-top coherent EUV, lab X-ray and quantum sources — each page says which quantities are live, derived or inert, and carries its own grade copied from the matrix.

-   **[Processes](../processes/index.md)** · 8 pages

    ---

    What happens after the aerial image — film, resist, bake, development — and the deep-layer paths that bypass the lens. Thin film is ✅ Implemented. Heralded ghost lithography, a projection of an electron-beam writer that does not exist, is 🧪 Theoretical. Each page states its own grade, and the [process index](../processes/index.md) lists them side by side.

-   **[Optimization & research](../research-modules.md)** · ILT · OPC · SRAF · patterning · stochastics

    ---

    ILT, OPC and photon shot noise are ✅ Implemented. SRAF, multiple patterning and LER/LWR are 🔶 Simplified. The quantum and MNSL models are 🧪 Theoretical. Each has its own row in the matrix.

</div>

## Check what is real

Nothing in this section claims more than the [capability matrix](../capability-matrix.md), the single source of truth for the four grades — ✅ Implemented, 🔶 Simplified, 🧪 Theoretical, 🗺️ Planned (defined in its [status taxonomy](../capability-matrix.md#status-taxonomy)). Every technical page opens with a **Status** line copied from its matrix rows, every figure caption ends with the model grades it rests on, and every Python example on these pages is run in CI with its printed output checked. When a page and the matrix disagree, the matrix wins and the page is the bug.

A ✅ grade means the code computes its stated model and is validated against closed forms and independent numerical references. It does not mean the model is calibrated to wafers: resist parameters are illustrative, the mask is thin, and the engine stops at the developed resist.

**Where next:** [Getting started](../getting-started.md) · [Simulation pipeline](../pipeline.md) · [Capability matrix](../capability-matrix.md)
