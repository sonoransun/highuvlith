//! Python bindings for the heralded electron–photon ghost lithography
//! research module ([`highuvlith_core::ghost`], 🧪 Theoretical) and the
//! free-electron formulas it rests on
//! ([`highuvlith_core::source_models::physics`]).
//!
//! The classes mirror the core types one to one: [`PyPairSource`] (the pair
//! source), [`PyHeraldChannel`] (photon arm, gate and electron path),
//! [`PyGhostOptics`] (the two imaging arms) and [`PyHeraldedWriter`] (the
//! three together with an architecture). They are frozen value objects,
//! compared by value; every constructor validates through the core, so a bad
//! parameter is a `ValueError` carrying the core's message.
//!
//! Results: [`PyGhostImageResult`] holds its two images as
//! `AerialImageResult`s built once; [`PyCountedExposureResult`] hands numpy
//! read-only views of its three dose maps (no copy, see `py_arrays`).
//! Counting budgets, the entanglement witness and the edge statistics cross
//! as plain dicts keyed by the core field names. The ghost image, the Monte
//! Carlo exposure and the array-level functions release the GIL.
//!
//! Nothing here is an engineering prediction: no heralded electron writer
//! exists, and every `design_point` preset is an assumption set (the core
//! module's `# Model status`). Writers and results therefore carry `status`
//! ("🧪") and `notes`.

use std::hash::{Hash, Hasher};

use numpy::{IntoPyArray, PyArray2, PyReadonlyArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

use highuvlith_core::error::LithographyError;
use highuvlith_core::ghost::{
    self, CountedExposure, CountedExposureResult, DoseControl, EdgeStatistics, EprWitness,
    GateStatistics, GhostImage, GhostOptics, HeraldChannel, HeraldedWriter, HeraldingBudget,
    PairSource, SpatialCorrelation, WriterArchitecture,
};
use highuvlith_core::source_models::physics;
use highuvlith_core::source_models::smith_purcell::electron_gamma_beta;
use highuvlith_core::types::Complex64;

use crate::py_config::{warn_if_incommensurate, PyGridConfig, PyMaskConfig};
use crate::py_results::PyAerialImageResult;

const STATUS: &str = "🧪";

// Stated approximations, from the core module's `# Model status`.
const NOTE_NO_WRITER: &str = "no such writer exists: its gated column, energy filter and \
     demagnifying optics are assumptions; the 2026 experiment post-selected coincidences and \
     imaged, it exposed no resist";
const NOTE_POSITION_ONLY: &str = "near-field ghost writing uses only the position correlation, \
     which classically correlated pairs also give; entanglement is certified, not exploited: it is not what would write";
const NOTE_MODEL: &str = "Gaussian correlation, uniform emitter illumination, incoherent image, \
     periodic field; the pair probability is an input";
const NOTE_MODEL_PROBE: &str = "Gaussian probe, periodic field; the pair probability is an input";
const NOTE_QUANTA: &str = "each electron is one counted quantum in a Gaussian blur: no scattering \
     or proximity effect, no resist chemistry, no development (the Poisson roughness is the \
     primary shot-noise floor; the counted-versus-Poisson ratio counts primaries only and is a \
     best case: a random energy deposit per primary dilutes it, see \
     energy_deposition_noise_ratio)";
const NOTE_BUCKET: &str = "mask_bucket: the herald says that a photon passed the mask, not where, \
     so the dose per pixel stays Poisson; this project's extrapolation of the ghost-imaging \
     experiment";
const NOTE_ADDRESSED: &str = "addressed: assumes a position-resolving herald detector and a gate \
     quota per address pixel; this project's extrapolation of the ghost-imaging experiment (no \
     published proposal found)";
const NOTE_PROBE: &str = "scanned_probe: number correlation only, no ghost image; the address \
     blur is the probe size and every herald is accepted";
const NOTE_IMAGE_VALUES: &str = "values are the delivered electron dose relative to the clear \
     field (`image` includes the uniform background), not an optical intensity";
const NOTE_EXPOSURE_SETUP: &str = "the address pixel is the simulation pixel; both exposures have \
     the same expected dose; roughness is measured against the noise-free edges of each row";
const NOTE_COUNTED: &str = "counted dose: a quota of gates per address pixel under a broad beam \
     (the unheralded electrons are a uniform Poisson background, of which a clear pixel receives \
     the share of the open fraction); the noise is suppressed only on length scales longer than \
     the address blur";
const NOTE_COUNTED_PROBE: &str = "counted_probe dose: a quota of gates per pixel of a scanned \
     probe (every electron of a gate lands at the address, no uniform background); the noise is \
     suppressed only on length scales longer than the probe";
const NOTE_PIXEL: &str = "electrons are binned per address pixel and deposited as pixel-averaged \
     dose: the sampled noise variance is sigma_b^2/(sigma_b^2 + a^2/6) of the continuum closed \
     forms (0.98 at 1 nm pixels and a 3 nm blur); a resist blur below the pixel is rejected, and \
     so are, for a counted dose, an address blur below the pixel and fewer than 0.5 gates in \
     the least open exposed pixel (at the limit sigma_w = a the binned counted noise lies about \
     4-7 % from the closed form)";
const NOTE_POISSON: &str = "Poisson dose control: the writer exposure is a second independent \
     Poisson sample (a conventional writer, or a ghost writer with a bucket detector)";

fn value_err(e: impl std::fmt::Display) -> PyErr {
    PyValueError::new_err(e.to_string())
}

/// A `ValueError` in the core's wording (`invalid parameter: name = value
/// (reason)`), for arguments the core's closed forms accept without a check.
fn invalid(name: &'static str, value: f64, reason: &'static str) -> PyErr {
    value_err(LithographyError::InvalidParameter {
        name,
        value,
        reason,
    })
}

fn require_positive(name: &'static str, value: f64) -> PyResult<()> {
    if value.is_finite() && value > 0.0 {
        Ok(())
    } else {
        Err(invalid(name, value, "must be positive and finite"))
    }
}

fn require_non_negative(name: &'static str, value: f64) -> PyResult<()> {
    if value.is_finite() && value >= 0.0 {
        Ok(())
    } else {
        Err(invalid(name, value, "must be non-negative and finite"))
    }
}

fn require_fraction(name: &'static str, value: f64) -> PyResult<()> {
    if (0.0..=1.0).contains(&value) {
        Ok(())
    } else {
        Err(invalid(name, value, "must be in [0, 1]"))
    }
}

fn parse_architecture(tag: &str) -> PyResult<WriterArchitecture> {
    WriterArchitecture::parse(tag).ok_or_else(|| {
        PyValueError::new_err(format!(
            "architecture must be 'mask_bucket', 'addressed' or 'scanned_probe', got '{tag}'"
        ))
    })
}

fn control_tag(control: DoseControl) -> &'static str {
    match control {
        DoseControl::Poisson => "poisson",
        DoseControl::Counted => "counted",
        DoseControl::CountedProbe => "counted_probe",
    }
}

fn parse_control(tag: &str) -> PyResult<DoseControl> {
    match tag {
        "poisson" => Ok(DoseControl::Poisson),
        "counted" => Ok(DoseControl::Counted),
        "counted_probe" => Ok(DoseControl::CountedProbe),
        _ => Err(PyValueError::new_err(format!(
            "control must be 'poisson', 'counted' or 'counted_probe', got '{tag}'"
        ))),
    }
}

/// Hash of a list of floats that agrees with `==` on them (−0.0 is folded
/// onto +0.0; validated parameters are never NaN).
fn hash_floats(values: &[f64]) -> u64 {
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    for value in values {
        (value + 0.0).to_bits().hash(&mut hasher);
    }
    hasher.finish()
}

fn source_floats(s: &PairSource) -> Vec<f64> {
    let mut v = vec![
        s.electron_energy_kev,
        s.beam_current_pa,
        s.photon_wavelength_nm,
        s.pair_probability,
    ];
    if let Some(c) = &s.spatial {
        v.extend([
            c.position_correlation_nm,
            c.momentum_correlation_per_um,
            c.illuminated_radius_um,
            c.collection_na,
        ]);
    }
    v
}

fn channel_floats(c: &HeraldChannel) -> [f64; 8] {
    [
        c.collection_efficiency,
        c.detector_efficiency,
        c.dark_count_rate_hz,
        c.gate_window_ps,
        c.timing_jitter_ps,
        c.blanker_leakage,
        c.filter_leakage,
        c.electron_transmission,
    ]
}

fn optics_floats(o: &GhostOptics) -> [f64; 3] {
    [
        o.electron_demagnification,
        o.photon_magnification,
        o.column_blur_nm,
    ]
}

/// The entanglement witness as a Python dict (keys = `EprWitness` fields).
fn witness_dict<'py>(py: Python<'py>, w: &EprWitness) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("position_correlation_nm", w.position_correlation_nm)?;
    d.set_item("momentum_correlation_per_um", w.momentum_correlation_per_um)?;
    d.set_item("uncertainty_product", w.uncertainty_product)?;
    d.set_item("variance_product", w.variance_product)?;
    d.set_item("entangled", w.entangled)?;
    d.set_item("steering", w.steering)?;
    d.set_item("schmidt_number", w.schmidt_number)?;
    Ok(d)
}

/// The counting budget as a Python dict: every `HeraldingBudget` field, the
/// per-gate statistics flattened, plus `variance_reduction`.
fn budget_dict<'py>(py: Python<'py>, b: &HeraldingBudget) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("acceptance", b.acceptance)?;
    d.set_item("electron_rate_hz", b.electron_rate_hz)?;
    d.set_item("pair_rate_hz", b.pair_rate_hz)?;
    d.set_item("herald_rate_hz", b.herald_rate_hz)?;
    d.set_item("gate_rate_hz", b.gate_rate_hz)?;
    d.set_item("gate_duty", b.gate_duty)?;
    d.set_item("capture_probability", b.capture_probability)?;
    d.set_item("delivery_probability", b.gates.delivery_probability)?;
    d.set_item("accidentals_per_gate", b.gates.accidentals_per_gate)?;
    d.set_item("leakage_per_gate", b.gates.leakage_per_gate)?;
    d.set_item("signal_rate_hz", b.signal_rate_hz)?;
    d.set_item("accidental_rate_hz", b.accidental_rate_hz)?;
    d.set_item("leakage_rate_hz", b.leakage_rate_hz)?;
    d.set_item("delivered_rate_hz", b.delivered_rate_hz)?;
    d.set_item("background_fraction", b.background_fraction)?;
    d.set_item("coincidence_to_accidental", b.coincidence_to_accidental)?;
    d.set_item("fano_factor", b.fano_factor)?;
    d.set_item("variance_reduction", b.gates.variance_reduction())?;
    d.set_item("delivered_current_pa", b.delivered_current_pa)?;
    Ok(d)
}

/// Edge statistics as a Python dict (keys = `EdgeStatistics` fields).
fn edge_dict<'py>(py: Python<'py>, e: &EdgeStatistics) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("ler_3sigma_nm", e.ler_3sigma_nm)?;
    d.set_item("lwr_3sigma_nm", e.lwr_3sigma_nm)?;
    d.set_item("cd_mean_nm", e.cd_mean_nm)?;
    d.set_item("rows_measured", e.rows_measured)?;
    d.set_item("rows_lost", e.rows_lost)?;
    Ok(d)
}

// ============================================================================
// Pair source
// ============================================================================

/// A source of correlated electron–photon pairs (🧪 Theoretical): a
/// free-electron beam and an emitter that turns a fraction of the electrons
/// into pairs.
///
/// `electron_energy_kev` is the kinetic energy (keV), `beam_current_pa` the
/// current at the emitter (pA), `photon_wavelength_nm` the centre wavelength
/// of the collected photons (nm) and `pair_probability` the photons
/// delivered into the collection optics per incident electron, in (0, 1].
///
/// The four spatial arguments describe an extended emitter (a membrane
/// crossed by a broad beam), all referred to the emitter plane, and must be
/// given together or not at all: `position_correlation_nm` Δx₋ = rms width
/// of x_e − x_γ per axis (nm); `momentum_correlation_per_um` Δk₊ = rms width
/// of k_e + k_γ per axis (rad/µm); `illuminated_radius_um` the radius of the
/// uniformly illuminated disc (µm); `collection_na` the numerical aperture
/// of the photon collection. Without them the source is a single guided
/// mode (a photonic-chip resonator), which heralds but carries no image.
///
/// Raises `ValueError` for a non-physical parameter, including correlation
/// widths below the two uncertainty-relation floors Δx₋ ≥ 1/(4π·NA/λ + Δk₊)
/// (λ/(4π·NA) for Δk₊ → 0) and Δk₊ ≥ 1/R.
#[pyclass(name = "PairSource", frozen)]
#[derive(Clone)]
pub struct PyPairSource {
    inner: PairSource,
}

#[pymethods]
impl PyPairSource {
    #[new]
    #[pyo3(signature = (
        electron_energy_kev, beam_current_pa, photon_wavelength_nm, pair_probability,
        position_correlation_nm=None, momentum_correlation_per_um=None,
        illuminated_radius_um=None, collection_na=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        electron_energy_kev: f64,
        beam_current_pa: f64,
        photon_wavelength_nm: f64,
        pair_probability: f64,
        position_correlation_nm: Option<f64>,
        momentum_correlation_per_um: Option<f64>,
        illuminated_radius_um: Option<f64>,
        collection_na: Option<f64>,
    ) -> PyResult<Self> {
        let spatial = match (
            position_correlation_nm,
            momentum_correlation_per_um,
            illuminated_radius_um,
            collection_na,
        ) {
            (Some(position), Some(momentum), Some(radius), Some(na)) => Some(SpatialCorrelation {
                position_correlation_nm: position,
                momentum_correlation_per_um: momentum,
                illuminated_radius_um: radius,
                collection_na: na,
            }),
            (None, None, None, None) => None,
            _ => {
                return Err(PyValueError::new_err(
                    "position_correlation_nm, momentum_correlation_per_um, illuminated_radius_um \
                     and collection_na must be given together (an extended emitter) or not at \
                     all (a single-mode source)",
                ))
            }
        };
        let inner = PairSource {
            electron_energy_kev,
            beam_current_pa,
            photon_wavelength_nm,
            pair_probability,
            spatial,
        };
        inner.validate().map_err(value_err)?;
        Ok(Self { inner })
    }

    /// A membrane emitter with the scalar-Airy reference correlations (🧪):
    /// the position correlation is the Gaussian with the Airy pattern's FWHM,
    /// Δx₋ = 0.2185·λ/NA (a convention for aberration-free optics, not a
    /// limit; Airy tails and the transition-radiation pattern are not
    /// modelled), and the momentum correlation is the transverse
    /// wavenumber spread of the beam, Δk₊ = k_e·α for an rms divergence α
    /// per axis (`divergence_urad`, µrad). The defaults are the ASSUMED
    /// design point `membrane_design_point()`. Raises `ValueError` if the
    /// divergence is below the uncertainty floor Δk₊ ≥ 1/R of the illuminated disc.
    #[staticmethod]
    #[pyo3(signature = (
        electron_energy_kev=200.0, beam_current_pa=1000.0, photon_wavelength_nm=550.0,
        collection_na=0.58, divergence_urad=0.2, illuminated_radius_um=100.0,
        pair_probability=7.1e-5,
    ))]
    fn membrane(
        electron_energy_kev: f64,
        beam_current_pa: f64,
        photon_wavelength_nm: f64,
        collection_na: f64,
        divergence_urad: f64,
        illuminated_radius_um: f64,
        pair_probability: f64,
    ) -> PyResult<Self> {
        let inner = PairSource::membrane(
            electron_energy_kev,
            beam_current_pa,
            photon_wavelength_nm,
            collection_na,
            divergence_urad,
            illuminated_radius_um,
            pair_probability,
        )
        .map_err(value_err)?;
        Ok(Self { inner })
    }

    /// A single-guided-mode emitter (an electron passing a photonic-chip
    /// resonator): number and time correlation only, no spatial correlation
    /// (🧪). The defaults are the ASSUMED design point
    /// `photonic_chip_design_point()`.
    #[staticmethod]
    #[pyo3(signature = (
        electron_energy_kev=120.0, beam_current_pa=1000.0, photon_wavelength_nm=1550.0,
        pair_probability=0.025,
    ))]
    fn guided_mode(
        electron_energy_kev: f64,
        beam_current_pa: f64,
        photon_wavelength_nm: f64,
        pair_probability: f64,
    ) -> PyResult<Self> {
        let inner = PairSource::guided_mode(
            electron_energy_kev,
            beam_current_pa,
            photon_wavelength_nm,
            pair_probability,
        )
        .map_err(value_err)?;
        Ok(Self { inner })
    }

    /// The membrane source of the 2026 TU Wien experiment (Preimesberger et
    /// al., Nature Physics 2026, doi:10.1038/s41567-026-03506-x) as
    /// reported: 200 keV, about 10 pA through a 50 nm silicon membrane,
    /// photons at 550 nm within NA 0.17, measured Δx₋ ≤ 1.164 µm and
    /// Δk₊ ≤ 0.487 µm⁻¹. `pair_probability` (6.4e-7) is here the probability
    /// of a DETECTED photon per electron without a mask, a ratio derived
    /// from the stated rates (not a number the article gives); pair it with
    /// `HeraldChannel.tu_wien_2026()`.
    #[staticmethod]
    fn tu_wien_2026() -> Self {
        Self {
            inner: PairSource::tu_wien_2026(),
        }
    }

    /// An ASSUMED membrane source for a writer — a design point, not a
    /// machine (🧪): the same 200 keV column at 1 nA over a 200 µm disc,
    /// 0.2 µrad divergence, collection at NA 0.58 at the scalar-Airy
    /// reference (Δx₋ = 207 nm, ASSUMING aberration-free imaging over a
    /// 200 nm band — optimistic: the experiment stopped down to NA 0.17) and
    /// 7.1e-5 photons at the detector per electron (the experiment's 6.4e-7
    /// ÷ an assumed detector efficiency of 0.45, a datasheet value, × 10 for
    /// the full aperture × 5 for a 200 nm band, ASSUMING a flat spectrum;
    /// optics losses included: use a channel with
    /// `collection_efficiency = 1`).
    #[staticmethod]
    fn membrane_design_point() -> Self {
        Self {
            inner: PairSource::membrane_design_point(),
        }
    }

    /// The photonic-chip pair source of Feist et al. (Science 377, 777,
    /// 2022) as demonstrated: 120 keV, 46 pA, photons near 1550 nm in one
    /// guided mode, 4.6e-5 DETECTED photons per electron. No spatial
    /// correlation: such a source heralds, it does not image.
    #[staticmethod]
    fn photonic_chip_2022() -> Self {
        Self {
            inner: PairSource::photonic_chip_2022(),
        }
    }

    /// An ASSUMED photonic-chip source for a writer — a design point (🧪):
    /// the demonstrated intrinsic generation probability of about 2.5 % per
    /// electron at 1 nA; fibre and detector losses belong to the channel.
    #[staticmethod]
    fn photonic_chip_design_point() -> Self {
        Self {
            inner: PairSource::photonic_chip_design_point(),
        }
    }

    /// Electron kinetic energy (keV).
    #[getter]
    fn electron_energy_kev(&self) -> f64 {
        self.inner.electron_energy_kev
    }

    /// Beam current at the emitter (pA).
    #[getter]
    fn beam_current_pa(&self) -> f64 {
        self.inner.beam_current_pa
    }

    /// Centre wavelength of the collected photons (nm).
    #[getter]
    fn photon_wavelength_nm(&self) -> f64 {
        self.inner.photon_wavelength_nm
    }

    /// Photons delivered into the collection optics per incident electron.
    #[getter]
    fn pair_probability(&self) -> f64 {
        self.inner.pair_probability
    }

    /// Δx₋: rms width of x_e − x_γ per axis at the emitter (nm); `None`
    /// for a single-mode source.
    #[getter]
    fn position_correlation_nm(&self) -> Option<f64> {
        self.inner.spatial.map(|s| s.position_correlation_nm)
    }

    /// Δk₊: rms width of k_e + k_γ per axis (rad/µm); `None` for a
    /// single-mode source.
    #[getter]
    fn momentum_correlation_per_um(&self) -> Option<f64> {
        self.inner.spatial.map(|s| s.momentum_correlation_per_um)
    }

    /// Radius of the uniformly illuminated disc on the emitter (µm); `None`
    /// for a single-mode source.
    #[getter]
    fn illuminated_radius_um(&self) -> Option<f64> {
        self.inner.spatial.map(|s| s.illuminated_radius_um)
    }

    /// Numerical aperture of the photon collection optics; `None` for a
    /// single-mode source.
    #[getter]
    fn collection_na(&self) -> Option<f64> {
        self.inner.spatial.map(|s| s.collection_na)
    }

    /// True for an extended emitter with position and momentum correlations
    /// (it can carry a ghost image); False for a single-mode source.
    #[getter]
    fn has_spatial_correlation(&self) -> bool {
        self.inner.spatial.is_some()
    }

    /// Lorentz factor γ = 1 + T/(m_e c²) of the electrons.
    fn gamma(&self) -> f64 {
        self.inner.gamma()
    }

    /// Electron speed β = v/c.
    fn beta(&self) -> f64 {
        self.inner.beta()
    }

    /// Relativistic de Broglie wavelength hc / sqrt(T (T + 2 m_e c²)) (pm).
    fn electron_wavelength_pm(&self) -> f64 {
        self.inner.electron_wavelength_pm()
    }

    /// Electron wavenumber 2π/λ_e (rad/nm).
    fn electron_wavenumber_per_nm(&self) -> f64 {
        self.inner.electron_wavenumber_per_nm()
    }

    /// Photon energy hc/λ (eV): the energy the heralded electron lost.
    fn photon_energy_ev(&self) -> f64 {
        self.inner.photon_energy_ev()
    }

    /// Electrons per second at the emitter, I/e (1/s).
    fn electron_rate_hz(&self) -> f64 {
        self.inner.electron_rate_hz()
    }

    /// Pairs per second delivered into the collection optics (1/s).
    fn pair_rate_hz(&self) -> f64 {
        self.inner.pair_rate_hz()
    }

    /// Largest deflection of an electron by the recoil of a collected
    /// photon, k_γ·NA/k_e (µrad); `None` for a single-mode source.
    fn recoil_angle_urad(&self) -> Option<f64> {
        self.inner.recoil_angle_urad()
    }

    /// rms beam divergence per axis that corresponds to the stored momentum
    /// correlation, Δk₊/k_e (µrad); `None` for a single-mode source.
    fn divergence_urad(&self) -> Option<f64> {
        self.inner.divergence_urad()
    }

    /// Entanglement witness of the stored correlation widths (see
    /// `epr_witness`) as a dict, or `None` for a single-mode source.
    fn witness<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
        self.inner
            .witness()
            .map(|w| witness_dict(py, &w))
            .transpose()
    }

    fn __eq__(&self, other: &Self) -> bool {
        self.inner == other.inner
    }

    fn __hash__(&self) -> u64 {
        hash_floats(&source_floats(&self.inner))
    }

    fn __repr__(&self) -> String {
        let s = &self.inner;
        let head = format!(
            "PairSource({} keV, {} pA, λ={} nm, pair_probability={:e}",
            s.electron_energy_kev, s.beam_current_pa, s.photon_wavelength_nm, s.pair_probability
        );
        match &s.spatial {
            Some(c) => format!(
                "{head}, Δx₋={:.4} nm, Δk₊={:.4} rad/µm, R={} µm, NA={})",
                c.position_correlation_nm,
                c.momentum_correlation_per_um,
                c.illuminated_radius_um,
                c.collection_na
            ),
            None => format!("{head}, single mode)"),
        }
    }
}

// ============================================================================
// Herald channel
// ============================================================================

/// The photon arm, the gate it drives and the electron path to the wafer
/// (🧪 Theoretical). The defaults are the core's `design_point()`: an
/// ASSUMED herald chain, none of it demonstrated as a gated electron column.
///
/// `collection_efficiency` — transmission of the photon optics from the
/// emitter to the detector, the pattern mask excluded, in (0, 1];
/// `detector_efficiency` — detection efficiency of the herald detector, in
/// (0, 1]; `dark_count_rate_hz` — its dark counts (Hz); `gate_window_ps` —
/// width of the gate that admits the partner electron (ps);
/// `timing_jitter_ps` — rms jitter of the herald relative to its electron
/// (ps); `blanker_leakage` — fraction of the beam that passes a closed gate,
/// in [0, 1]; `filter_leakage` — fraction of the electrons WITHOUT a
/// detected herald that reach the resist while the gate is open (the beam
/// tail the energy filter passes plus every electron that lost the photon
/// energy without its photon being detected; 1 without a filter; the
/// default 4.8e-3 is the TU Wien energy slit); `electron_transmission` —
/// probability that a partner electron inside its gate reaches the resist,
/// in (0, 1] (default 0.35, the TU Wien partner efficiency).
#[pyclass(name = "HeraldChannel", frozen)]
#[derive(Clone)]
pub struct PyHeraldChannel {
    inner: HeraldChannel,
}

#[pymethods]
impl PyHeraldChannel {
    #[new]
    #[pyo3(signature = (
        collection_efficiency=1.0, detector_efficiency=0.9, dark_count_rate_hz=100.0,
        gate_window_ps=100.0, timing_jitter_ps=20.0, blanker_leakage=1e-6,
        filter_leakage=4.8e-3, electron_transmission=0.35,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        collection_efficiency: f64,
        detector_efficiency: f64,
        dark_count_rate_hz: f64,
        gate_window_ps: f64,
        timing_jitter_ps: f64,
        blanker_leakage: f64,
        filter_leakage: f64,
        electron_transmission: f64,
    ) -> PyResult<Self> {
        let inner = HeraldChannel {
            collection_efficiency,
            detector_efficiency,
            dark_count_rate_hz,
            gate_window_ps,
            timing_jitter_ps,
            blanker_leakage,
            filter_leakage,
            electron_transmission,
        };
        inner.validate().map_err(value_err)?;
        Ok(Self { inner })
    }

    /// The lossless limit: every pair is detected, gated and delivered, and
    /// nothing else reaches the wafer (100 ps gate, no jitter).
    #[staticmethod]
    fn ideal() -> Self {
        Self {
            inner: HeraldChannel::ideal(),
        }
    }

    /// The detection chain of the 2026 TU Wien experiment, its coincidence
    /// post-selection read as a gate: about 130 dark counts/s, a ±25 ns
    /// window, no blanker; `electron_transmission` 0.35 (true coincidences
    /// per detected photon) and `filter_leakage` 4.8e-3 (share of the beam
    /// through the energy slit) are ratios derived from the stated rates,
    /// not numbers the article gives.
    /// The optical efficiencies are 1 because `PairSource.tu_wien_2026()`
    /// counts detected photons.
    #[staticmethod]
    fn tu_wien_2026() -> Self {
        Self {
            inner: HeraldChannel::tu_wien_2026(),
        }
    }

    /// An ASSUMED herald chain for a writer — a design point (🧪): a
    /// 90 %-efficient detector with 100 Hz of dark counts, a 100 ps gate
    /// with 20 ps rms jitter, a blanker extinction of 1e-6, and the energy
    /// filter leakage (4.8e-3) and partner efficiency (0.35) of the TU Wien
    /// experiment. Equal to `HeraldChannel()`.
    #[staticmethod]
    fn design_point() -> Self {
        Self {
            inner: HeraldChannel::design_point(),
        }
    }

    /// Transmission of the photon optics, the pattern mask excluded.
    #[getter]
    fn collection_efficiency(&self) -> f64 {
        self.inner.collection_efficiency
    }

    /// Detection efficiency of the herald detector.
    #[getter]
    fn detector_efficiency(&self) -> f64 {
        self.inner.detector_efficiency
    }

    /// Dark-count rate of the herald detector (Hz).
    #[getter]
    fn dark_count_rate_hz(&self) -> f64 {
        self.inner.dark_count_rate_hz
    }

    /// Width of the gate that admits the partner electron (ps).
    #[getter]
    fn gate_window_ps(&self) -> f64 {
        self.inner.gate_window_ps
    }

    /// rms jitter of the herald relative to its electron (ps).
    #[getter]
    fn timing_jitter_ps(&self) -> f64 {
        self.inner.timing_jitter_ps
    }

    /// Fraction of the beam that passes a closed gate.
    #[getter]
    fn blanker_leakage(&self) -> f64 {
        self.inner.blanker_leakage
    }

    /// Fraction of the electrons without a detected herald that reach the
    /// resist while the gate is open.
    #[getter]
    fn filter_leakage(&self) -> f64 {
        self.inner.filter_leakage
    }

    /// Probability that a partner electron inside its gate reaches the
    /// resist.
    #[getter]
    fn electron_transmission(&self) -> f64 {
        self.inner.electron_transmission
    }

    /// Probability that the partner electron arrives inside its gate:
    /// erf(τ / (2√2·σ_t)) for a gate τ centred on a Gaussian arrival-time
    /// error of rms σ_t (1 without jitter).
    fn capture_probability(&self) -> f64 {
        self.inner.capture_probability()
    }

    /// Counting budget for `source` and an `acceptance` in (0, 1] (the
    /// share of the heralds that opens a gate: the pattern's open
    /// fraction). Returns a dict: `acceptance`; the rates (1/s)
    /// `electron_rate_hz`, `pair_rate_hz`, `herald_rate_hz`, `gate_rate_hz`,
    /// `signal_rate_hz` (heralded partners delivered), `accidental_rate_hz`,
    /// `leakage_rate_hz`, `delivered_rate_hz`; `gate_duty`;
    /// `capture_probability`; the per-gate statistics `delivery_probability`
    /// (q), `accidentals_per_gate` (μ_a) and `leakage_per_gate` (ρ);
    /// `background_fraction` (delivered electrons that are not heralded
    /// partners); `coincidence_to_accidental` (`inf` without background);
    /// `fano_factor` (variance/mean of the electrons delivered by a fixed
    /// number of gates, 1 = Poisson); `variance_reduction` = q²/(q + μ_a +
    /// ρ), which maps formally onto the figure of merit κ_e·κ_γ of Koppell
    /// et al. (New J. Phys. 27, 023012, 2025; their ungated κ_γ counts every
    /// unheralded electron passing the filter) and equals 1 − F only for
    /// ρ = 0 (1 − F = (q² − ρ²)/(q + μ_a + ρ)); `delivered_current_pa` (pA).
    /// Raises
    /// `ValueError` when gates would overlap (gate rate × window ≥ 1).
    #[pyo3(signature = (source, acceptance=1.0))]
    fn budget<'py>(
        &self,
        py: Python<'py>,
        source: &PyPairSource,
        acceptance: f64,
    ) -> PyResult<Bound<'py, PyDict>> {
        let budget = self
            .inner
            .budget(&source.inner, acceptance)
            .map_err(value_err)?;
        budget_dict(py, &budget)
    }

    /// Beam current (pA) at which the accidentals inside the gates reach
    /// 1/`target_ratio` of the delivered partners, e·p_c·η_e/(ratio·τ·f);
    /// dark counts and blanker leakage are not included. `inf` with a
    /// perfect energy filter (`filter_leakage = 0`).
    fn current_limit_pa(&self, target_ratio: f64) -> PyResult<f64> {
        require_positive("target_ratio", target_ratio)?;
        Ok(self.inner.current_limit_pa(target_ratio))
    }

    fn __eq__(&self, other: &Self) -> bool {
        self.inner == other.inner
    }

    fn __hash__(&self) -> u64 {
        hash_floats(&channel_floats(&self.inner))
    }

    fn __repr__(&self) -> String {
        let c = &self.inner;
        format!(
            "HeraldChannel(collection_efficiency={}, detector_efficiency={}, \
             dark_count_rate_hz={}, gate_window_ps={}, timing_jitter_ps={}, \
             blanker_leakage={:e}, filter_leakage={:.6}, electron_transmission={})",
            c.collection_efficiency,
            c.detector_efficiency,
            c.dark_count_rate_hz,
            c.gate_window_ps,
            c.timing_jitter_ps,
            c.blanker_leakage,
            c.filter_leakage,
            c.electron_transmission
        )
    }
}

// ============================================================================
// Ghost optics
// ============================================================================

/// The two imaging arms of a ghost writer (🧪 Theoretical; the defaults are
/// an ASSUMED column). `electron_demagnification` — from the emitter plane
/// to the wafer (wafer length = emitter length / this);
/// `photon_magnification` — from the emitter plane to the mask (it sets the
/// mask feature scale only); `column_blur_nm` — rms blur of the electron
/// column at the wafer (nm), added in quadrature to the demagnified
/// position correlation (for a scanned probe it is the probe size).
#[pyclass(name = "GhostOptics", frozen)]
#[derive(Clone)]
pub struct PyGhostOptics {
    inner: GhostOptics,
}

#[pymethods]
impl PyGhostOptics {
    #[new]
    #[pyo3(signature = (electron_demagnification=200.0, photon_magnification=10.0, column_blur_nm=1.0))]
    fn new(
        electron_demagnification: f64,
        photon_magnification: f64,
        column_blur_nm: f64,
    ) -> PyResult<Self> {
        let inner = GhostOptics {
            electron_demagnification,
            photon_magnification,
            column_blur_nm,
        };
        inner.validate().map_err(value_err)?;
        Ok(Self { inner })
    }

    /// The 2026 TU Wien experiment referred to its sample plane: no
    /// demagnification, the 9.5× photon magnification onto the mask, no
    /// column blur (the measured correlation width already contains every
    /// blur of the experiment).
    #[staticmethod]
    fn tu_wien_2026() -> Self {
        Self {
            inner: GhostOptics::tu_wien_2026(),
        }
    }

    /// Demagnification of the electron arm from the emitter to the wafer.
    #[getter]
    fn electron_demagnification(&self) -> f64 {
        self.inner.electron_demagnification
    }

    /// Magnification of the photon arm from the emitter to the mask.
    #[getter]
    fn photon_magnification(&self) -> f64 {
        self.inner.photon_magnification
    }

    /// rms blur of the electron column at the wafer (nm).
    #[getter]
    fn column_blur_nm(&self) -> f64 {
        self.inner.column_blur_nm
    }

    /// Size of a mask feature per unit wafer feature: photon magnification
    /// × electron demagnification.
    fn mask_scale(&self) -> f64 {
        self.inner.mask_scale()
    }

    fn __eq__(&self, other: &Self) -> bool {
        self.inner == other.inner
    }

    fn __hash__(&self) -> u64 {
        hash_floats(&optics_floats(&self.inner))
    }

    fn __repr__(&self) -> String {
        format!(
            "GhostOptics(electron_demagnification={}, photon_magnification={}, column_blur_nm={})",
            self.inner.electron_demagnification,
            self.inner.photon_magnification,
            self.inner.column_blur_nm
        )
    }
}

// ============================================================================
// Results
// ============================================================================

/// Ghost image of a mask with the budget that produced it
/// (`HeraldedWriter.image`, 🧪 Theoretical).
///
/// `image` and `ideal` are `AerialImageResult`s, so `intensity`, `x_nm`,
/// `cross_section()`, `image_contrast()`, `cd()` … are available — but the
/// values are the DELIVERED ELECTRON DOSE relative to the clear field, not
/// an optical intensity: `ideal` is the design convolved with the address
/// blur, `image` the same with the uniform background of accidentals and
/// leakage, `(ideal + β)/(1 + β)`. An incoherent image on a periodic field.
#[pyclass(name = "GhostImageResult", frozen)]
pub struct PyGhostImageResult {
    image: Py<PyAerialImageResult>,
    ideal: Py<PyAerialImageResult>,
    open_fraction: f64,
    background_ratio: f64,
    address_blur_nm: f64,
    contrast: f64,
    ideal_contrast: f64,
    budget: HeraldingBudget,
    architecture: WriterArchitecture,
}

/// Wrap a core [`GhostImage`] (the two maps become `AerialImageResult`s).
fn ghost_image_result(
    py: Python<'_>,
    image: GhostImage,
    architecture: WriterArchitecture,
) -> PyResult<PyGhostImageResult> {
    let wrap = |grid| Py::new(py, PyAerialImageResult::from_grid2d(grid));
    Ok(PyGhostImageResult {
        image: wrap(image.image)?,
        ideal: wrap(image.ideal)?,
        open_fraction: image.open_fraction,
        background_ratio: image.background_ratio,
        address_blur_nm: image.address_blur_nm,
        contrast: image.contrast,
        ideal_contrast: image.ideal_contrast,
        budget: image.budget,
        architecture,
    })
}

#[pymethods]
impl PyGhostImageResult {
    /// Delivered dose relative to the clear field, background included
    /// (an `AerialImageResult`; not an optical intensity).
    #[getter]
    fn image(&self, py: Python<'_>) -> Py<PyAerialImageResult> {
        self.image.clone_ref(py)
    }

    /// The same without background: the design convolved with the address
    /// blur (an `AerialImageResult`).
    #[getter]
    fn ideal(&self, py: Python<'_>) -> Py<PyAerialImageResult> {
        self.ideal.clone_ref(py)
    }

    /// Open fraction of the design (the acceptance of the heralds).
    #[getter]
    fn open_fraction(&self) -> f64 {
        self.open_fraction
    }

    /// Uniform background β relative to the clear-field signal,
    /// open fraction × (μ_a + ρ)/q.
    #[getter]
    fn background_ratio(&self) -> f64 {
        self.background_ratio
    }

    /// rms distance at the wafer between an electron's address and where it
    /// lands (nm).
    #[getter]
    fn address_blur_nm(&self) -> f64 {
        self.address_blur_nm
    }

    /// Michelson contrast (max − min)/(max + min) of `image`.
    #[getter]
    fn contrast(&self) -> f64 {
        self.contrast
    }

    /// Michelson contrast of `ideal`.
    #[getter]
    fn ideal_contrast(&self) -> f64 {
        self.ideal_contrast
    }

    /// The counting budget at this open fraction (dict; see
    /// `HeraldChannel.budget`).
    #[getter]
    fn budget<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        budget_dict(py, &self.budget)
    }

    /// Capability badge: "🧪" (theoretical research model).
    #[getter]
    fn status(&self) -> &'static str {
        STATUS
    }

    /// The model's stated approximations.
    #[getter]
    fn notes(&self) -> Vec<&'static str> {
        let mut notes = vec![NOTE_NO_WRITER, NOTE_IMAGE_VALUES];
        notes.extend(match self.architecture {
            WriterArchitecture::ScannedProbe => [NOTE_PROBE, NOTE_MODEL_PROBE],
            _ => [NOTE_POSITION_ONLY, NOTE_MODEL],
        });
        notes
    }

    fn __repr__(&self) -> String {
        let (ny, nx) = self.image.get().intensity.dim();
        format!(
            "GhostImageResult({ny}x{nx}, open_fraction={:.4}, address_blur={:.4} nm, \
             contrast={:.4} (ideal {:.4}), background_ratio={:.3e})",
            self.open_fraction,
            self.address_blur_nm,
            self.contrast,
            self.ideal_contrast,
            self.background_ratio
        )
    }
}

/// Monte Carlo of an electron exposure with and without counting, for the
/// same design and the same mean dose (`HeraldedWriter.expose`,
/// `simulate_counted_exposure`; 🧪 Theoretical).
///
/// The three dose maps are deposited energies relative to the clear field,
/// indexed `[y, x]`, and are read-only numpy views of the result's buffers
/// (no copy; `.copy()` for a writable array). `poisson` is the reference
/// exposure with independent Poisson counts; `writer` is the exposure under
/// the requested dose control (`dose_control`).
#[pyclass(name = "CountedExposureResult", frozen)]
pub struct PyCountedExposureResult {
    inner: CountedExposureResult,
    pixel_nm: f64,
    threshold: f64,
    control: DoseControl,
}

#[pymethods]
impl PyCountedExposureResult {
    /// Noise-free deposited dose: the ghost image after the resist blur,
    /// `(ny, nx)`, relative to the clear field.
    #[getter]
    fn expected_dose<'py>(slf: &Bound<'py, Self>) -> Bound<'py, PyArray2<f64>> {
        crate::py_arrays::readonly_view(&slf.get().inner.expected_dose, slf.as_any())
    }

    /// One realization (the last) of the Poisson reference exposure,
    /// `(ny, nx)`.
    #[getter]
    fn poisson_dose<'py>(slf: &Bound<'py, Self>) -> Bound<'py, PyArray2<f64>> {
        crate::py_arrays::readonly_view(&slf.get().inner.poisson_dose, slf.as_any())
    }

    /// One realization (the last) of the exposure under the requested dose
    /// control, `(ny, nx)`.
    #[getter]
    fn writer_dose<'py>(slf: &Bound<'py, Self>) -> Bound<'py, PyArray2<f64>> {
        crate::py_arrays::readonly_view(&slf.get().inner.writer_dose, slf.as_any())
    }

    /// Edge statistics of the Poisson reference, pooled over rows and
    /// realizations: a dict with `ler_3sigma_nm` (3 × rms edge displacement
    /// about its mean, nm), `lwr_3sigma_nm` (3 × rms width, nm),
    /// `cd_mean_nm`, `rows_measured` and `rows_lost`. NaN roughness when no
    /// row has a feature through the field centre.
    #[getter]
    fn poisson<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        edge_dict(py, &self.inner.poisson)
    }

    /// Edge statistics under the requested dose control (same keys as
    /// `poisson`).
    #[getter]
    fn writer<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        edge_dict(py, &self.inner.writer)
    }

    /// Clear-field electron density (1/nm²): 0.0624 per µC/cm².
    #[getter]
    fn electrons_per_nm2(&self) -> f64 {
        self.inner.electrons_per_nm2
    }

    /// Mean electrons per address pixel at the clear field.
    #[getter]
    fn electrons_per_pixel(&self) -> f64 {
        self.inner.electrons_per_pixel
    }

    /// Variance of the deposited dose on the clear-field plateau, Poisson
    /// reference (NaN when the design has no plateau).
    #[getter]
    fn poisson_noise_variance(&self) -> f64 {
        self.inner.poisson_noise_variance
    }

    /// The same under the requested dose control.
    #[getter]
    fn writer_noise_variance(&self) -> f64 {
        self.inner.writer_noise_variance
    }

    /// `writer_noise_variance / poisson_noise_variance` as sampled (NaN
    /// without a plateau).
    #[getter]
    fn measured_noise_ratio(&self) -> f64 {
        self.inner.writer_noise_variance / self.inner.poisson_noise_variance
    }

    /// Closed-form prediction of that ratio (`noise_variance_ratio`; 1 for
    /// Poisson dose control).
    #[getter]
    fn predicted_noise_ratio(&self) -> f64 {
        self.inner.predicted_noise_ratio
    }

    /// Closed-form 3σ edge roughness of the Poisson reference (nm): 3 ×
    /// `shot_noise_edge_sigma_nm` (isolated edge at half dose, linearized).
    #[getter]
    fn predicted_poisson_ler_3sigma_nm(&self) -> f64 {
        3.0 * self.inner.predicted_poisson_edge_sigma_nm
    }

    /// Address (= simulation) pixel (nm).
    #[getter]
    fn pixel_nm(&self) -> f64 {
        self.pixel_nm
    }

    /// Field edges `(x_min, x_max, y_min, y_max)` in nm, the field centred
    /// on 0 — the `extent` for `imshow(dose, origin="lower", ...)`.
    #[getter]
    fn extent_nm(&self) -> (f64, f64, f64, f64) {
        let (ny, nx) = self.inner.expected_dose.dim();
        let half_x = 0.5 * nx as f64 * self.pixel_nm;
        let half_y = 0.5 * ny as f64 * self.pixel_nm;
        (-half_x, half_x, -half_y, half_y)
    }

    /// Print threshold the edges were measured at, as a fraction of the
    /// clear-field dose.
    #[getter]
    fn threshold(&self) -> f64 {
        self.threshold
    }

    /// Dose control of the `writer` exposure: "counted" (a quota of gates
    /// per address pixel under a broad beam), "counted_probe" (the same for
    /// a scanned probe, no uniform background) or "poisson" (no per-pixel
    /// control).
    #[getter]
    fn dose_control(&self) -> &'static str {
        control_tag(self.control)
    }

    /// Capability badge: "🧪" (theoretical research model).
    #[getter]
    fn status(&self) -> &'static str {
        STATUS
    }

    /// The model's stated approximations.
    #[getter]
    fn notes(&self) -> Vec<&'static str> {
        vec![
            NOTE_NO_WRITER,
            NOTE_QUANTA,
            NOTE_EXPOSURE_SETUP,
            NOTE_PIXEL,
            match self.control {
                DoseControl::Counted => NOTE_COUNTED,
                DoseControl::CountedProbe => NOTE_COUNTED_PROBE,
                DoseControl::Poisson => NOTE_POISSON,
            },
        ]
    }

    fn __repr__(&self) -> String {
        let (ny, nx) = self.inner.expected_dose.dim();
        format!(
            "CountedExposureResult({ny}x{nx}, {}, LER 3σ: Poisson {:.3} nm, writer {:.3} nm, \
             noise ratio {:.3} (predicted {:.3}))",
            control_tag(self.control),
            self.inner.poisson.ler_3sigma_nm,
            self.inner.writer.ler_3sigma_nm,
            self.inner.writer_noise_variance / self.inner.poisson_noise_variance,
            self.inner.predicted_noise_ratio
        )
    }
}

// ============================================================================
// The writer
// ============================================================================

/// A heralded electron writer (🧪 Theoretical — a research projection; no
/// such machine exists): a pair source, a herald channel, the optics and an
/// architecture.
///
/// `channel=None` is `HeraldChannel.design_point()` and `optics=None` is
/// `GhostOptics()`. `architecture` says how the pattern reaches the
/// electrons: "mask_bucket" (ghost projection: an optical mask and a bucket
/// detector in the photon arm; Poisson dose per pixel), "addressed" (a
/// position-resolving herald detector and a quota of gates per address
/// pixel; counted dose) or "scanned_probe" (a probe that dwells on a pixel
/// until its quota of heralded electrons has passed; counted dose, needs no
/// spatial correlation). Raises `ValueError` for an unknown tag and for a
/// ghost architecture with a single-mode source.
///
/// The process does not use the projection-imaging engine: the image is the
/// incoherent ghost image of the design and the "resist" is a threshold on
/// the blurred density of counted electrons. Mask coordinates are
/// wafer-scale, as everywhere in the package.
#[pyclass(name = "HeraldedWriter", frozen)]
#[derive(Clone)]
pub struct PyHeraldedWriter {
    inner: HeraldedWriter,
}

impl PyHeraldedWriter {
    fn notes_for(architecture: WriterArchitecture) -> Vec<&'static str> {
        let mut notes = vec![NOTE_NO_WRITER];
        notes.extend(match architecture {
            WriterArchitecture::MaskBucket => vec![NOTE_BUCKET, NOTE_POSITION_ONLY, NOTE_MODEL],
            WriterArchitecture::Addressed => vec![NOTE_ADDRESSED, NOTE_POSITION_ONLY, NOTE_MODEL],
            WriterArchitecture::ScannedProbe => vec![NOTE_PROBE, NOTE_MODEL_PROBE],
        });
        notes.push(NOTE_QUANTA);
        notes
    }

    fn derive(
        &self,
        open_fraction: f64,
        address_pixel_nm: f64,
        dose_uc_cm2: f64,
        resist_blur_nm: f64,
    ) -> PyResult<Vec<highuvlith_core::source::DerivedQuantity>> {
        let exposure = CountedExposure {
            dose_uc_cm2,
            resist_blur_nm,
            ..CountedExposure::default()
        };
        self.inner
            .derived_quantities(open_fraction, address_pixel_nm, &exposure)
            .map_err(value_err)
    }
}

#[pymethods]
impl PyHeraldedWriter {
    #[new]
    #[pyo3(signature = (source, channel=None, optics=None, architecture="addressed"))]
    fn new(
        source: &PyPairSource,
        channel: Option<PyRef<'_, PyHeraldChannel>>,
        optics: Option<PyRef<'_, PyGhostOptics>>,
        architecture: &str,
    ) -> PyResult<Self> {
        let inner = HeraldedWriter {
            source: source.inner,
            channel: channel.map_or_else(HeraldChannel::default, |c| c.inner),
            optics: optics.map_or_else(GhostOptics::default, |o| o.inner),
            architecture: parse_architecture(architecture)?,
        };
        inner.validate().map_err(value_err)?;
        Ok(Self { inner })
    }

    /// The 2026 TU Wien experiment as a ghost imager: its source, its
    /// detection chain and its optics referred to the sample plane, the
    /// mask in the photon arm and a bucket detector ("mask_bucket"). The
    /// reported experiment imaged the mask with electrons that never met
    /// it; nothing was written.
    #[staticmethod]
    fn tu_wien_2026() -> Self {
        Self {
            inner: HeraldedWriter::tu_wien_2026(),
        }
    }

    /// An ASSUMED membrane writer of the given architecture (🧪): the
    /// design points of the source, the herald chain and the optics
    /// (`PairSource.membrane_design_point()`, `HeraldChannel.design_point()`,
    /// `GhostOptics()`). No such machine exists; it extrapolates the
    /// demonstrated pair physics to a gated, demagnifying column.
    #[staticmethod]
    #[pyo3(signature = (architecture="addressed"))]
    fn membrane_writer(architecture: &str) -> PyResult<Self> {
        Ok(Self {
            inner: HeraldedWriter::membrane_writer(parse_architecture(architecture)?),
        })
    }

    /// An ASSUMED scanned probe fed by a photonic-chip source — a design
    /// point (🧪): `PairSource.photonic_chip_design_point()`, the
    /// design-point herald chain with 50 % photon collection, the partner
    /// efficiency 0.57 measured for that source, a filter leakage derived
    /// from the same measurement (the zero-loss tail its Klyshko efficiencies
    /// imply, 0.96 %, plus the partners of photons this chain fails to
    /// herald: 0.01745 in all), and a probe of 2 nm rms radius.
    #[staticmethod]
    fn chip_probe() -> Self {
        Self {
            inner: HeraldedWriter::chip_probe(),
        }
    }

    /// The pair source.
    #[getter]
    fn source(&self) -> PyPairSource {
        PyPairSource {
            inner: self.inner.source,
        }
    }

    /// The herald channel.
    #[getter]
    fn channel(&self) -> PyHeraldChannel {
        PyHeraldChannel {
            inner: self.inner.channel,
        }
    }

    /// The imaging arms.
    #[getter]
    fn optics(&self) -> PyGhostOptics {
        PyGhostOptics {
            inner: self.inner.optics,
        }
    }

    /// How the pattern reaches the electrons: "mask_bucket", "addressed"
    /// or "scanned_probe".
    #[getter]
    fn architecture(&self) -> &'static str {
        self.inner.architecture.tag()
    }

    /// rms distance at the wafer between an electron's address and where
    /// it lands (nm): the demagnified position correlation and the column
    /// blur in quadrature for the ghost architectures, the column blur (the
    /// probe size) for a scanned probe.
    fn address_blur_nm(&self) -> PyResult<f64> {
        self.inner.address_blur_nm().map_err(value_err)
    }

    /// The counting budget for a pattern of the given `open_fraction` in
    /// (0, 1] (dict; see `HeraldChannel.budget`). A scanned probe accepts
    /// every herald, whatever the open fraction.
    #[pyo3(signature = (open_fraction=1.0))]
    fn budget<'py>(&self, py: Python<'py>, open_fraction: f64) -> PyResult<Bound<'py, PyDict>> {
        let budget = self.inner.budget(open_fraction).map_err(value_err)?;
        budget_dict(py, &budget)
    }

    /// Ghost image of `mask` on `grid` (a `GhostImageResult`): the open
    /// fraction of every pixel (the area-weighted intensity transmittance
    /// of the thin mask) convolved with the address blur on the periodic
    /// field, plus the uniform background of this writer's budget at the
    /// mask's open fraction. Warns when a periodic mask does not fit the
    /// field a whole number of times; raises `ValueError` for a fully
    /// opaque mask. Releases the GIL.
    fn image(
        &self,
        py: Python<'_>,
        mask: &PyMaskConfig,
        grid: &PyGridConfig,
    ) -> PyResult<PyGhostImageResult> {
        warn_if_incommensurate(&mask.inner, &grid.inner)?;
        let image = py
            .allow_threads(|| self.inner.image(&mask.inner, &grid.inner))
            .map_err(value_err)?;
        ghost_image_result(py, image, self.inner.architecture)
    }

    /// Monte Carlo exposure of `mask` on `grid` with this writer's dose
    /// control and with the Poisson reference of the same mean dose (a
    /// `CountedExposureResult`). `dose_uc_cm2` is the clear-field dose of
    /// primary electrons (µC/cm²), `resist_blur_nm` the rms Gaussian blur
    /// of the deposited energy (nm), `threshold` the print threshold as a
    /// fraction of the clear-field dose, in (0, 1); `realizations`
    /// independent fields are sampled from `seed` (reproducible). Edges are
    /// measured on the feature through the field centre of every row (lines
    /// along y). The address pixel is the grid pixel, and `resist_blur_nm`
    /// must be at least `grid.pixel_nm` (the electrons are binned per pixel;
    /// a finer blur is not resolved): otherwise `ValueError`. For a counted
    /// dose ("addressed", "scanned_probe") the writer's address blur must
    /// also be at least `grid.pixel_nm` and every exposed pixel must receive
    /// at least 0.5 gates on average, the least open one included (binning
    /// erases where an electron lands
    /// inside its pixel, and far fewer gates add quota noise): otherwise
    /// `ValueError` — refine the grid, raise the dose, or use the closed
    /// form. Also raises `ValueError` above 5e7 electrons or 1e11 gates per
    /// realization. Releases the GIL.
    #[pyo3(signature = (mask, grid, dose_uc_cm2=100.0, resist_blur_nm=3.0, threshold=0.5, realizations=8, seed=2026))]
    #[allow(clippy::too_many_arguments)]
    fn expose(
        &self,
        py: Python<'_>,
        mask: &PyMaskConfig,
        grid: &PyGridConfig,
        dose_uc_cm2: f64,
        resist_blur_nm: f64,
        threshold: f64,
        realizations: usize,
        seed: u64,
    ) -> PyResult<PyCountedExposureResult> {
        warn_if_incommensurate(&mask.inner, &grid.inner)?;
        let exposure = CountedExposure {
            dose_uc_cm2,
            resist_blur_nm,
            threshold,
            realizations,
            seed,
        };
        let inner = py
            .allow_threads(|| self.inner.expose(&mask.inner, &grid.inner, &exposure))
            .map_err(value_err)?;
        Ok(PyCountedExposureResult {
            inner,
            pixel_nm: grid.inner.pixel_nm,
            threshold,
            control: self.inner.architecture.dose_control(),
        })
    }

    /// Seconds to deliver `dose_uc_cm2` (µC/cm²) to `area_um2` (µm²) of
    /// exposed resist for a pattern of the given open fraction, no
    /// overheads: the clear-field charge over the rate at which electrons
    /// land on the exposed resist, R_g·(q + a·(μ_a + ρ)). Under a broad beam
    /// ("mask_bucket", "addressed") only the share a (the open fraction) of
    /// the stray electrons lands on the pattern; a scanned probe puts every
    /// electron on its address (a → 1). An "addressed" field also waits for
    /// its slowest open pixel: the time is multiplied by
    /// E[max of M Gamma(N)]/N for N gates per clear pixel of
    /// `address_pixel_nm` (nm) and M open pixels per field (at the design
    /// point and 100 µC/cm²: × 2.58 at the default fully open field, × 2.51
    /// for a half-open pattern; derived quantity `quota_fill_time_factor`).
    #[pyo3(signature = (dose_uc_cm2, area_um2, open_fraction=1.0, address_pixel_nm=1.0))]
    fn write_time_s(
        &self,
        dose_uc_cm2: f64,
        area_um2: f64,
        open_fraction: f64,
        address_pixel_nm: f64,
    ) -> PyResult<f64> {
        require_positive("dose_uc_cm2", dose_uc_cm2)?;
        require_non_negative("area_um2", area_um2)?;
        self.inner
            .write_time_s(dose_uc_cm2, area_um2, open_fraction, address_pixel_nm)
            .map_err(value_err)
    }

    /// The writer's physics as a list of `(name, value, unit, note)` tuples
    /// (kinematics, correlations and witness, counting budget, shot noise,
    /// write time) for a pattern of the given open fraction, exposed at
    /// `dose_uc_cm2` (µC/cm²) with `resist_blur_nm` (nm) on address pixels
    /// of `address_pixel_nm` (nm). Informational, like
    /// `SourceConfig.derived_quantities()`. The witness entries are absent
    /// for a single-mode source, the field entries for a scanned probe, and
    /// `mask_scale` is reported for "mask_bucket" only. `fano_factor` is
    /// that of all the electrons of a fixed number of gates;
    /// `pixel_fano_factor` that of the electrons in a clear address pixel
    /// (1 − q²/(q + a·(μ_a + ρ)) under a broad beam, whose stray electrons
    /// spread over the field; the gates' Fano factor for a scanned probe; 1
    /// for a bucket detector), which sets `noise_variance_ratio`.
    /// `equivalent_poisson_dose` is the dose at which a Poisson exposure has
    /// the same primary-counting noise (a best case: see
    /// `energy_deposition_noise_ratio`); `time_per_um2` is at this open
    /// fraction (see `write_time_s`; for "addressed" it includes
    /// `quota_fill_time_factor`, the wait for the slowest pixel), while `wafer_time` / `wafer_time_years` are the
    /// charge of a fully exposed 300 mm wafer at the current delivered with
    /// every herald accepted (no overheads) — absent when the gates would
    /// overlap at full acceptance.
    #[pyo3(signature = (open_fraction=0.5, address_pixel_nm=1.0, dose_uc_cm2=100.0, resist_blur_nm=3.0))]
    fn derived_quantities(
        &self,
        open_fraction: f64,
        address_pixel_nm: f64,
        dose_uc_cm2: f64,
        resist_blur_nm: f64,
    ) -> PyResult<Vec<(String, f64, String, String)>> {
        Ok(self
            .derive(open_fraction, address_pixel_nm, dose_uc_cm2, resist_blur_nm)?
            .into_iter()
            .map(|q| (q.name, q.value, q.unit, q.note))
            .collect())
    }

    /// Value of one derived quantity by name, or `None` if this writer does
    /// not report it (as `SourceConfig.derived_quantity`).
    #[pyo3(signature = (name, open_fraction=0.5, address_pixel_nm=1.0, dose_uc_cm2=100.0, resist_blur_nm=3.0))]
    fn derived_quantity(
        &self,
        name: &str,
        open_fraction: f64,
        address_pixel_nm: f64,
        dose_uc_cm2: f64,
        resist_blur_nm: f64,
    ) -> PyResult<Option<f64>> {
        Ok(self
            .derive(open_fraction, address_pixel_nm, dose_uc_cm2, resist_blur_nm)?
            .into_iter()
            .find(|q| q.name == name)
            .map(|q| q.value))
    }

    /// Capability badge: "🧪" (theoretical research model).
    #[getter]
    fn status(&self) -> &'static str {
        STATUS
    }

    /// The model's stated approximations.
    #[getter]
    fn notes(&self) -> Vec<&'static str> {
        Self::notes_for(self.inner.architecture)
    }

    fn __eq__(&self, other: &Self) -> bool {
        self.inner == other.inner
    }

    fn __hash__(&self) -> u64 {
        let mut values = source_floats(&self.inner.source);
        values.extend(channel_floats(&self.inner.channel));
        values.extend(optics_floats(&self.inner.optics));
        values.push(match self.inner.architecture {
            WriterArchitecture::MaskBucket => 0.0,
            WriterArchitecture::Addressed => 1.0,
            WriterArchitecture::ScannedProbe => 2.0,
        });
        hash_floats(&values)
    }

    fn __repr__(&self) -> String {
        let w = &self.inner;
        let blur = w
            .address_blur_nm()
            .map_or_else(|_| "n/a".to_string(), |b| format!("{b:.4} nm"));
        format!(
            "HeraldedWriter(architecture='{}', {} keV, {} pA, λ={} nm, address_blur={blur}, {STATUS})",
            w.architecture.tag(),
            w.source.electron_energy_kev,
            w.source.beam_current_pa,
            w.source.photon_wavelength_nm
        )
    }
}

// ============================================================================
// Functions
// ============================================================================

/// Entanglement witness of an electron–photon pair from its correlation
/// widths: `position_correlation_nm` Δx₋ = Δ(x_e − x_γ) (nm) and
/// `momentum_correlation_per_um` Δk₊ = Δ(k_e + k_γ) (rad/µm), rms per
/// transverse axis. Returns a dict: the two widths, `uncertainty_product`
/// u = Δx₋·Δk₊, `variance_product` u² (every separable state has ≥ 1,
/// Mancini–Giovannetti–Vitali–Tombesi), `entangled` (u² < 1), `steering`
/// (u < 1/2, Reid's criterion met by the widths alone; False is not a
/// refutation) and `schmidt_number` (½(u + 1/u) per axis for the PURE
/// double-Gaussian state with this product, 1 for u ≥ 1; a measured, mixed
/// state does not fix its mode count).
#[pyfunction]
fn epr_witness<'py>(
    py: Python<'py>,
    position_correlation_nm: f64,
    momentum_correlation_per_um: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let witness = ghost::epr_witness(position_correlation_nm, momentum_correlation_per_um)
        .map_err(value_err)?;
    witness_dict(py, &witness)
}

/// Fano factor (variance/mean) of the number of electrons delivered when
/// the exposure stops after a fixed number of gates:
/// `F = [q(1 − q) + μ_a + ρ(1 + ρ)] / (q + μ_a + ρ)` with `q` =
/// `delivery_probability` in [0, 1], `μ_a` = `accidentals_per_gate` and `ρ`
/// = `leakage_per_gate` (both ≥ 0). 0 for a lossless channel, 1 − q for a
/// lossy clean one, 1 (Poisson) when nothing is delivered.
#[pyfunction]
#[pyo3(signature = (delivery_probability, accidentals_per_gate=0.0, leakage_per_gate=0.0))]
fn counted_fano(
    delivery_probability: f64,
    accidentals_per_gate: f64,
    leakage_per_gate: f64,
) -> PyResult<f64> {
    require_fraction("delivery_probability", delivery_probability)?;
    require_non_negative("accidentals_per_gate", accidentals_per_gate)?;
    require_non_negative("leakage_per_gate", leakage_per_gate)?;
    Ok(ghost::counted_fano(
        delivery_probability,
        accidentals_per_gate,
        leakage_per_gate,
    ))
}

/// Fano factor of the count in one region that receives a random share
/// `share` in [0, 1] of a total whose Fano factor is `total_fano`:
/// `1 − share·(1 − total_fano)`. Random partition restores Poisson
/// statistics — why a bucket-detector ghost writer cannot reduce local shot
/// noise.
#[pyfunction]
fn partitioned_fano(total_fano: f64, share: f64) -> PyResult<f64> {
    require_non_negative("total_fano", total_fano)?;
    require_fraction("share", share)?;
    Ok(ghost::partitioned_fano(total_fano, share))
}

/// Ratio of the dose-noise variance of a counted (quota-controlled)
/// exposure to that of a Poisson exposure of the same mean dose, after a
/// Gaussian resist blur of rms `resist_blur_nm` (nm):
/// `1 − (1 − F)·4π σ_b²·[p₀(a/(√2 s))/a]²` with `s² = σ_b² + σ_w²`, the
/// address pixel `a` = `address_pixel_nm` and the address blur `σ_w` =
/// `address_blur_nm` (`a = 0` gives the continuum limit
/// `1 − (1 − F)·σ_b²/(σ_b² + σ_w²)`). 1 without resist blur: counting
/// suppresses the noise only on length scales longer than the address blur.
#[pyfunction]
fn noise_variance_ratio(
    fano_factor: f64,
    address_pixel_nm: f64,
    address_blur_nm: f64,
    resist_blur_nm: f64,
) -> PyResult<f64> {
    require_non_negative("fano_factor", fano_factor)?;
    require_non_negative("address_pixel_nm", address_pixel_nm)?;
    require_non_negative("address_blur_nm", address_blur_nm)?;
    require_non_negative("resist_blur_nm", resist_blur_nm)?;
    Ok(ghost::noise_variance_ratio(
        fano_factor,
        address_pixel_nm,
        address_blur_nm,
        resist_blur_nm,
    ))
}

/// rms position noise (nm) of an isolated edge printed at half the clear
/// dose by Poisson-distributed electrons:
/// `sqrt(σ_w² + σ_b²) / (2 σ_b sqrt(n̄))` with the clear-field density `n̄`
/// = `electrons_per_nm2` (1/nm²; 0.0624 per µC/cm²), the blur of the mean
/// image `σ_w` = `image_blur_nm` and the resist blur `σ_b` =
/// `resist_blur_nm` (nm). Linearized (valid while the noise is small
/// against the dose step); `inf` without resist blur or dose.
#[pyfunction]
fn shot_noise_edge_sigma_nm(
    electrons_per_nm2: f64,
    image_blur_nm: f64,
    resist_blur_nm: f64,
) -> PyResult<f64> {
    require_non_negative("electrons_per_nm2", electrons_per_nm2)?;
    require_non_negative("image_blur_nm", image_blur_nm)?;
    require_non_negative("resist_blur_nm", resist_blur_nm)?;
    Ok(ghost::shot_noise_edge_sigma_nm(
        electrons_per_nm2,
        image_blur_nm,
        resist_blur_nm,
    ))
}

/// Ghost image of a design (🧪 Theoretical): the probability density of
/// where the heralded electrons land, relative to a clear design.
///
/// `design` is a 2D float64 array `[y, x]` of the open fraction of every
/// address pixel, in [0, 1] (the mask transmittance referred to the wafer);
/// `pixel_nm` its pixel (nm); `address_blur_nm` the rms distance between an
/// electron's address and its landing point (nm); `background_ratio` β ≥ 0
/// a uniform background relative to the clear-field signal. Returns
/// `(T ⊛ g + β)/(1 + β)`, the same shape: the convolution is exact for
/// electrons admitted uniformly over each pixel and periodic over the
/// field (a blur wider than the field wraps around it). An incoherent
/// image. Releases the GIL.
#[pyfunction]
#[pyo3(signature = (design, pixel_nm, address_blur_nm, background_ratio=0.0))]
fn ghost_image<'py>(
    py: Python<'py>,
    design: PyReadonlyArray2<f64>,
    pixel_nm: f64,
    address_blur_nm: f64,
    background_ratio: f64,
) -> PyResult<Bound<'py, PyArray2<f64>>> {
    let design = design.as_array().to_owned();
    let image = py
        .allow_threads(|| ghost::ghost_image(&design, pixel_nm, address_blur_nm, background_ratio))
        .map_err(value_err)?;
    Ok(image.into_pyarray(py))
}

/// Monte Carlo of an electron exposure with and without counting, for the
/// same design and the same mean dose (🧪 Theoretical; a
/// `CountedExposureResult`).
///
/// `design` is a 2D float64 array `[y, x]` of open fractions in [0, 1] on
/// address pixels of `pixel_nm` (nm); `address_blur_nm` is the rms distance
/// between an electron's address and its landing point (nm). Every gate
/// delivers its partner with probability `delivery_probability` in (0, 1],
/// plus `accidentals_per_gate` and `leakage_per_gate` background electrons
/// on average (as in a budget dict). `control` is the writer's dose
/// control: "counted" (a quota of gates per address pixel under a broad
/// beam; the unheralded electrons are a uniform background over the
/// field), "counted_probe" (the same quota for a scanned probe: every
/// electron of a gate lands at its address) or "poisson" (a second
/// independent Poisson sample). `dose_uc_cm2` is the clear-field dose
/// (µC/cm²), `resist_blur_nm` the rms blur of the deposited energy (nm),
/// `threshold` the print threshold as a fraction of the clear dose, in
/// (0, 1); `realizations` fields are sampled from `seed` (reproducible).
///
/// The address pixel is the simulation pixel, and `resist_blur_nm` must be
/// at least `pixel_nm`, otherwise `ValueError`: the electrons are binned per
/// pixel and deposited as pixel-averaged dose, so the sampled noise variance
/// is σ_b²/(σ_b² + a²/6) of the continuum closed forms (0.98 for 1 nm
/// pixels and a 3 nm blur) and a coarser pixel would not resolve the blur.
/// For "counted" and "counted_probe" `address_blur_nm` must also be at
/// least `pixel_nm` (binning erases where an electron lands inside its
/// pixel; at σ_w = a the sampled ratio lies about 4–7 % from the closed
/// form) and every exposed pixel, the least open one included, must receive
/// at least 0.5 gates on average (far fewer, and the integer quotas add
/// noise): otherwise `ValueError` — refine
/// the grid, raise the dose, or use `predicted_noise_ratio`. "poisson" has
/// neither limit. Blurs wider than 1e4 pixels are rejected.
///
/// Edges are the threshold crossings of every row nearest the noise-free
/// edges of the feature through the field centre (lines along y); rows
/// without one are skipped. Electrons are counted quanta that deposit one
/// unit of energy within the resist blur: no scattering, secondary-electron
/// or resist-chemistry statistics. Raises `ValueError` for an unknown
/// `control` and above 5e7 electrons or 1e11 gates per realization.
/// Releases the GIL.
#[pyfunction]
#[pyo3(signature = (
    design, pixel_nm, address_blur_nm, delivery_probability=1.0, accidentals_per_gate=0.0,
    leakage_per_gate=0.0, control="counted", dose_uc_cm2=100.0, resist_blur_nm=3.0, threshold=0.5,
    realizations=8, seed=2026,
))]
#[allow(clippy::too_many_arguments)]
fn simulate_counted_exposure(
    py: Python<'_>,
    design: PyReadonlyArray2<f64>,
    pixel_nm: f64,
    address_blur_nm: f64,
    delivery_probability: f64,
    accidentals_per_gate: f64,
    leakage_per_gate: f64,
    control: &str,
    dose_uc_cm2: f64,
    resist_blur_nm: f64,
    threshold: f64,
    realizations: usize,
    seed: u64,
) -> PyResult<PyCountedExposureResult> {
    let design = design.as_array().to_owned();
    let gates = GateStatistics {
        delivery_probability,
        accidentals_per_gate,
        leakage_per_gate,
    };
    let control = parse_control(control)?;
    let exposure = CountedExposure {
        dose_uc_cm2,
        resist_blur_nm,
        threshold,
        realizations,
        seed,
    };
    let inner = py
        .allow_threads(|| {
            ghost::simulate_counted_exposure(
                &design,
                pixel_nm,
                address_blur_nm,
                &gates,
                control,
                &exposure,
            )
        })
        .map_err(value_err)?;
    Ok(PyCountedExposureResult {
        inner,
        pixel_nm,
        threshold,
        control,
    })
}

/// Deposited-energy noise ratio of a counted against a Poisson exposure
/// when every primary electron deposits a random energy:
/// `(CV² + R)/(CV² + 1)` for a primary-counting ratio `R` (`noise_ratio`,
/// ≥ 0, e.g. `predicted_noise_ratio`) and the squared coefficient of
/// variation CV² of the energy one primary deposits (`deposit_cv2`, ≥ 0;
/// `inf` gives 1). From Var Σε = N̄·Var ε + ⟨ε⟩²·Var N. The module's counted
/// results count primaries, so they are a best case: R for CV² = 0 (every
/// primary deposits the same energy), → 1 for large CV² (a 200 keV electron
/// crossing a resist much thinner than its inelastic mean free path; CV² = 5
/// turns 0.72 into 0.95).
#[pyfunction]
fn energy_deposition_noise_ratio(noise_ratio: f64, deposit_cv2: f64) -> PyResult<f64> {
    require_non_negative("noise_ratio", noise_ratio)?;
    ghost::energy_deposition_noise_ratio(noise_ratio, deposit_cv2).map_err(value_err)
}

/// Closed-form dose-noise variance of a dose control relative to a Poisson
/// exposure of the same mean dose, after the resist blur (see
/// `noise_variance_ratio`): 1 for `control="poisson"`; for "counted_probe"
/// the Fano factor of the gates enters (every electron of a gate lands at
/// its address); for "counted" (broad beam) the unheralded electrons are a
/// uniform Poisson background of which a clear pixel receives the share
/// `open_fraction` a, so only the partners are ordered and 1 − F is
/// replaced by q²/(q + a·(μ_a + ρ)) (`open_fraction` in (0, 1], default 1;
/// ignored by the other controls). The gate statistics are
/// `delivery_probability` q in (0, 1], `accidentals_per_gate` μ_a and
/// `leakage_per_gate` ρ (≥ 0), as in a budget dict; lengths in nm.
/// Continuum closed form: a sampled exposure on pixels of `a` nm lies below
/// it by the factor σ_b²/(σ_b² + a²/6).
#[pyfunction]
#[pyo3(signature = (
    control, delivery_probability, accidentals_per_gate=0.0, leakage_per_gate=0.0,
    address_pixel_nm=1.0, address_blur_nm=0.0, resist_blur_nm=3.0, open_fraction=1.0,
))]
#[allow(clippy::too_many_arguments)]
fn predicted_noise_ratio(
    control: &str,
    delivery_probability: f64,
    accidentals_per_gate: f64,
    leakage_per_gate: f64,
    address_pixel_nm: f64,
    address_blur_nm: f64,
    resist_blur_nm: f64,
    open_fraction: f64,
) -> PyResult<f64> {
    let control = parse_control(control)?;
    let gates = GateStatistics {
        delivery_probability,
        accidentals_per_gate,
        leakage_per_gate,
    };
    gates.validate().map_err(value_err)?;
    require_non_negative("address_pixel_nm", address_pixel_nm)?;
    require_non_negative("address_blur_nm", address_blur_nm)?;
    require_non_negative("resist_blur_nm", resist_blur_nm)?;
    if !(open_fraction > 0.0 && open_fraction <= 1.0) {
        return Err(invalid("open_fraction", open_fraction, "must be in (0, 1]"));
    }
    Ok(ghost::predicted_noise_ratio(
        control,
        &gates,
        open_fraction,
        address_pixel_nm,
        address_blur_nm,
        resist_blur_nm,
    ))
}

/// Relativistic de Broglie wavelength of an electron of kinetic energy
/// `electron_energy_kev` (keV), in pm: `hc / sqrt(T (T + 2 m_e c²))`
/// (2.508 pm at 200 keV).
#[pyfunction]
fn electron_wavelength_pm(electron_energy_kev: f64) -> PyResult<f64> {
    require_positive("electron_energy_kev", electron_energy_kev)?;
    Ok(physics::electron_wavelength_nm(electron_energy_kev) * 1e3)
}

/// Transition radiation of an electron of kinetic energy
/// `electron_energy_kev` (keV) crossing a planar vacuum/medium interface at
/// normal incidence (Ginzburg–Frank): photons per electron per unit ln ω
/// emitted into the vacuum within the cone of numerical aperture `na` in
/// (0, 1] around the surface normal (`na = 1` is the full hemisphere), for
/// a medium of complex refractive index `n + ik` at the emitted frequency.
/// `exit=False` is the electron ENTERING the medium (backward radiation),
/// `exit=True` the electron LEAVING it (forward radiation). Multiply by
/// ln(ω₂/ω₁) for a band over which the index is taken as constant.
///
/// A single interface of a semi-infinite medium: the two faces of a thin
/// film radiate coherently, so this is not a model of a membrane, and not an
/// adequate estimate of the 2026 TU Wien experiment (its off-normal mirror on
/// the entrance side detected 6–12× more than this yields into NA 0.17
/// about the normal). Returns `inf` for `exit=True` and a
/// lossless medium (`k = 0`) whose Cherenkov cone escapes into the cone of
/// integration (`0 ≤ n² − 1/β² ≤ na²`): the light generated along a
/// semi-infinite path leaves through the exit face, so the single-interface
/// yield is unbounded.
#[pyfunction]
#[pyo3(signature = (electron_energy_kev, n, k=0.0, na=1.0, exit=false))]
fn transition_radiation_yield(
    electron_energy_kev: f64,
    n: f64,
    k: f64,
    na: f64,
    exit: bool,
) -> PyResult<f64> {
    require_positive("electron_energy_kev", electron_energy_kev)?;
    require_positive("n", n)?;
    require_non_negative("k", k)?;
    if !(na > 0.0 && na <= 1.0) {
        return Err(invalid("na", na, "must be in (0, 1]"));
    }
    let (_, beta) = electron_gamma_beta(electron_energy_kev);
    let index = Complex64::new(n, k);
    let theta_max = if na >= 1.0 {
        std::f64::consts::FRAC_PI_2
    } else {
        na.asin()
    };
    Ok(physics::transition_radiation_yield(
        beta,
        index * index,
        theta_max,
        exit,
    ))
}

/// Transition-radiation yield of a perfect conductor into the full vacuum
/// hemisphere, in closed form: photons per electron of kinetic energy
/// `electron_energy_kev` (keV) per unit ln ω,
/// `(α/π)[(1 + β²)/(2β)·ln((1 + β)/(1 − β)) − 1]` (1.930e-3 at 200 keV).
#[pyfunction]
fn transition_radiation_yield_conductor(electron_energy_kev: f64) -> PyResult<f64> {
    require_positive("electron_energy_kev", electron_energy_kev)?;
    let (_, beta) = electron_gamma_beta(electron_energy_kev);
    Ok(physics::transition_radiation_yield_conductor(beta))
}

/// Register the ghost-lithography classes and functions.
pub fn register_ghost_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<PyPairSource>()?;
    m.add_class::<PyHeraldChannel>()?;
    m.add_class::<PyGhostOptics>()?;
    m.add_class::<PyHeraldedWriter>()?;
    m.add_class::<PyGhostImageResult>()?;
    m.add_class::<PyCountedExposureResult>()?;
    m.add_function(wrap_pyfunction!(epr_witness, m)?)?;
    m.add_function(wrap_pyfunction!(counted_fano, m)?)?;
    m.add_function(wrap_pyfunction!(partitioned_fano, m)?)?;
    m.add_function(wrap_pyfunction!(noise_variance_ratio, m)?)?;
    m.add_function(wrap_pyfunction!(shot_noise_edge_sigma_nm, m)?)?;
    m.add_function(wrap_pyfunction!(ghost_image, m)?)?;
    m.add_function(wrap_pyfunction!(predicted_noise_ratio, m)?)?;
    m.add_function(wrap_pyfunction!(energy_deposition_noise_ratio, m)?)?;
    m.add_function(wrap_pyfunction!(simulate_counted_exposure, m)?)?;
    m.add_function(wrap_pyfunction!(electron_wavelength_pm, m)?)?;
    m.add_function(wrap_pyfunction!(transition_radiation_yield, m)?)?;
    m.add_function(wrap_pyfunction!(transition_radiation_yield_conductor, m)?)?;
    Ok(())
}
