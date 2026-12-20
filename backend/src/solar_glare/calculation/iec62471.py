"""IEC 62471 and ICNIRP 2013 screening calculations for reflected glare."""

from functools import lru_cache
import math
from pathlib import Path

import numpy as np

from solar_glare.domain.studies import PanelArray

SUN_DIAMETER_RAD = 9.3e-3
SUN_SOLID_ANGLE_SR = 2.0 * np.pi * (1.0 - np.cos(SUN_DIAMETER_RAD / 2.0))
IEC_ALPHA_MIN_RAD = 0.0017
IEC_ALPHA_MAX_RAD = 0.1
IEC_SMALL_SOURCE_RAD = 0.011
IEC_THERMAL_TMAX_FACTOR = 50_000.0
IEC_BLUE_TMAX_FACTOR = 1_000_000.0
IEC_BLUE_SMALL_DOSE_J_M2 = 100.0
IEC_BLUE_SMALL_STEADY_LIMIT_W_M2 = 1.0
IEC_BLUE_EXEMPT_RADIANCE_W_SR_M2 = 100.0
IEC_BLUE_RG1_RADIANCE_W_SR_M2 = 10_000.0
IEC_BLUE_RG2_RADIANCE_W_SR_M2 = 4_000_000.0
IEC_BLUE_EXEMPT_DURATION_S = 10_000.0
IEC_BLUE_RG1_DURATION_S = 100.0
IEC_BLUE_RG2_DURATION_S = 0.25
IEC_THERMAL_ELV_FACTOR = 28_000.0
ICNIRP_THERMAL_ELV_FACTOR = 28_000.0
RISK_GROUPS = ("Exempt", "RG1", "RG2", "RG3")
_RISK_RANK = {label: rank for rank, label in enumerate(RISK_GROUPS)}
_SPECTRUM_PATH = Path(__file__).parent.parent / "data" / "IEC60904-3_2019_Table1.csv"

_BLUE_KNOTS_NM = np.array([
    300, 355, 360, 365, 370, 375, 380, 385, 390, 395, 400, 405, 410,
    415, 420, 425, 430, 435, 440, 445, 450, 455, 460, 465, 470, 475,
    480, 485, 490, 495, 500,
], dtype=float)
_BLUE_KNOTS_WEIGHT = np.array([
    0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.013, 0.025, 0.05,
    0.1, 0.2, 0.4, 0.8, 0.9, 0.95, 0.98, 1, 1, 0.97, 0.94, 0.9,
    0.8, 0.7, 0.62, 0.55, 0.45, 0.4, 0.22, 0.16, 0.1,
], dtype=float)
_THERMAL_KNOTS_NM = np.arange(380.0, 501.0, 5.0)
_THERMAL_KNOTS_WEIGHT = np.array([
    0.1, 0.13, 0.25, 0.5, 1, 2, 4, 8, 9, 9.5, 9.8, 10, 10, 9.7,
    9.4, 9, 8, 7, 6.2, 5.5, 4.5, 4, 2.2, 1.6, 1,
], dtype=float)
_ICNIRP_KNOTS_NM = np.array([
    380, 385, 390, 395, 400, 405, 410, 415, 420, 425, 430, 435,
    440, 445, 450, 600,
], dtype=float)
_ICNIRP_KNOTS_WEIGHT = np.array([
    0.01, 0.0125, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 0.9, 0.95,
    0.98, 1, 1, 1, 1, 1,
], dtype=float)


@lru_cache(maxsize=1)
def _reference_spectrum() -> tuple[np.ndarray, np.ndarray]:
    data = np.genfromtxt(_SPECTRUM_PATH, delimiter=",", skip_header=1)
    if data.ndim != 2 or data.shape[1] < 5 or data.shape[0] < 2:
        raise ValueError(f"Invalid IEC reference spectrum: {_SPECTRUM_PATH}")
    return data[:, 0], data[:, 4]


def _blue_weight(wavelength_nm: np.ndarray) -> np.ndarray:
    blue = np.zeros_like(wavelength_nm, dtype=float)
    tabulated = (wavelength_nm >= 300.0) & (wavelength_nm <= 500.0)
    blue[tabulated] = np.interp(
        wavelength_nm[tabulated], _BLUE_KNOTS_NM, _BLUE_KNOTS_WEIGHT
    )
    long_band = (wavelength_nm > 500.0) & (wavelength_nm <= 600.0)
    blue[long_band] = 10.0 ** ((450.0 - wavelength_nm[long_band]) / 50.0)
    blue[(wavelength_nm > 600.0) & (wavelength_nm <= 700.0)] = 0.001
    return blue


def _iec_thermal_weight(wavelength_nm: np.ndarray) -> np.ndarray:
    thermal = np.zeros_like(wavelength_nm, dtype=float)
    blue_violet = (wavelength_nm >= 380.0) & (wavelength_nm < 500.0)
    thermal[blue_violet] = 10.0 ** np.interp(
        wavelength_nm[blue_violet],
        _THERMAL_KNOTS_NM[:-1],
        np.log10(_THERMAL_KNOTS_WEIGHT[:-1]),
    )
    thermal[(wavelength_nm >= 500.0) & (wavelength_nm < 700.0)] = 1.0
    near_infrared = (wavelength_nm >= 700.0) & (wavelength_nm < 1050.0)
    thermal[near_infrared] = 10.0 ** (
        (700.0 - wavelength_nm[near_infrared]) / 500.0
    )
    thermal[(wavelength_nm >= 1050.0) & (wavelength_nm < 1150.0)] = 0.2
    tail = (wavelength_nm >= 1150.0) & (wavelength_nm < 1200.0)
    thermal[tail] = 0.2 * 10.0 ** (
        0.02 * (1150.0 - wavelength_nm[tail])
    )
    thermal[(wavelength_nm >= 1200.0) & (wavelength_nm < 1400.0)] = 0.02
    return thermal


def _icnirp_thermal_weight(wavelength_nm: np.ndarray) -> np.ndarray:
    thermal = np.zeros_like(wavelength_nm, dtype=float)
    visible = (wavelength_nm >= 380.0) & (wavelength_nm <= 600.0)
    thermal[visible] = np.interp(
        wavelength_nm[visible], _ICNIRP_KNOTS_NM, _ICNIRP_KNOTS_WEIGHT
    )
    thermal[(wavelength_nm > 600.0) & (wavelength_nm <= 700.0)] = 1.0
    near_infrared = (wavelength_nm > 700.0) & (wavelength_nm <= 1050.0)
    thermal[near_infrared] = 10.0 ** (
        (700.0 - wavelength_nm[near_infrared]) / 500.0
    )
    thermal[(wavelength_nm > 1050.0) & (wavelength_nm <= 1150.0)] = 0.2
    tail = (wavelength_nm > 1150.0) & (wavelength_nm <= 1200.0)
    thermal[tail] = 0.2 * 10.0 ** (
        0.02 * (1150.0 - wavelength_nm[tail])
    )
    thermal[(wavelength_nm > 1200.0) & (wavelength_nm <= 1400.0)] = 0.02
    return thermal


@lru_cache(maxsize=1)
def spectral_weight_factors() -> dict[str, float]:
    wavelength_nm, spectrum = _reference_spectrum()
    if wavelength_nm[0] > 200.0:
        wavelength_nm = np.concatenate(([200.0], wavelength_nm))
        spectrum = np.concatenate(([0.0], spectrum))
    total = float(np.trapezoid(spectrum, wavelength_nm))
    if total <= 0:
        raise ValueError("IEC reference spectrum has no positive irradiance")
    blue_band = (wavelength_nm >= 300.0) & (wavelength_nm <= 700.0)
    thermal_band = (wavelength_nm >= 380.0) & (wavelength_nm < 1400.0)
    return {
        "k_blue": float(np.trapezoid(
            spectrum[blue_band] * _blue_weight(wavelength_nm[blue_band]),
            wavelength_nm[blue_band],
        ) / total),
        "k_thermal_iec": float(np.trapezoid(
            spectrum[thermal_band] * _iec_thermal_weight(wavelength_nm[thermal_band]),
            wavelength_nm[thermal_band],
        ) / total),
        "k_thermal_icnirp": float(np.trapezoid(
            spectrum * _icnirp_thermal_weight(wavelength_nm), wavelength_nm
        ) / total),
    }


@lru_cache(maxsize=1)
def spectral_plot_data() -> dict:
    wavelength_nm, spectrum = _reference_spectrum()
    weights = spectral_weight_factors()
    selected = np.flatnonzero((wavelength_nm >= 280.0) & (wavelength_nm <= 1400.0))
    wl = wavelength_nm[selected]
    direct = spectrum[selected]
    blue = _blue_weight(wl)
    thermal = _iec_thermal_weight(wl)
    return {
        "wavelength_nm": wl.tolist(),
        "direct_spectrum_w_m2_nm": direct.tolist(),
        "blue_weight": blue.tolist(),
        "thermal_weight": thermal.tolist(),
        "blue_weighted_spectrum": (direct * blue).tolist(),
        "thermal_weighted_spectrum": (direct * thermal).tolist(),
        "weights": weights,
    }


def _interface_reflectance(
    cosine_incident: np.ndarray,
    cosine_substrate: np.ndarray,
    substrate_index: np.ndarray,
) -> np.ndarray:
    rs = (cosine_incident - substrate_index * cosine_substrate) / (
        cosine_incident + substrate_index * cosine_substrate
    )
    rp = (substrate_index * cosine_incident - cosine_substrate) / (
        substrate_index * cosine_incident + cosine_substrate
    )
    return (np.square(np.abs(rs)) + np.square(np.abs(rp))) / 2.0


def _layered_reflectance(
    incidence_deg: np.ndarray,
    wavelengths_nm: np.ndarray,
    substrate_index: np.ndarray,
    arc_index: float | None,
    arc_design_wavelength_nm: float,
) -> np.ndarray:
    incidence = np.radians(incidence_deg)[:, None]
    wavelengths = wavelengths_nm[None, :]
    sin0 = np.sin(incidence)
    cos0 = np.cos(incidence)
    sin_substrate = np.clip(sin0 / substrate_index[None, :], 0.0, 1.0)
    cos_substrate = np.sqrt(1.0 - np.square(sin_substrate))
    if arc_index is None:
        return _interface_reflectance(cos0, cos_substrate, substrate_index[None, :])

    cos_arc = np.sqrt(1.0 - np.square(sin0 / arc_index))
    thickness_nm = arc_design_wavelength_nm / (4.0 * arc_index)
    phase = (
        2.0 * np.pi * arc_index * thickness_nm / wavelengths * cos_arc
    )
    m11 = np.cos(phase)
    m22 = m11
    result = []
    for polarization in ("s", "p"):
        eta0 = cos0 if polarization == "s" else 1.0 / cos0
        eta_arc = (
            arc_index * cos_arc
            if polarization == "s"
            else arc_index / cos_arc
        )
        m12 = 1j * np.sin(phase) / eta_arc
        m21 = 1j * eta_arc * np.sin(phase)
        eta_substrate = (
            substrate_index[None, :] * cos_substrate
            if polarization == "s"
            else substrate_index[None, :] / cos_substrate
        )
        numerator = eta0 * (m11 + eta_substrate * m12) - (
            m21 + eta_substrate * m22
        )
        denominator = eta0 * (m11 + eta_substrate * m12) + (
            m21 + eta_substrate * m22
        )
        result.append(np.square(np.abs(numerator / denominator)))
    return (result[0] + result[1]) / 2.0


@lru_cache(maxsize=16)
def _solar_weighted_curve(
    glass_type: str,
    arc_index: float,
    arc_design_wavelength_nm: float,
) -> tuple[np.ndarray, np.ndarray]:
    if glass_type not in {"smooth", "smooth_arc"}:
        raise ValueError(f"Unsupported IEC spectral glass type: {glass_type}")
    wavelength_nm, spectrum = _reference_spectrum()
    band = (wavelength_nm >= 320.0) & (wavelength_nm <= 2500.0)
    wavelength_nm = wavelength_nm[band]
    spectrum = spectrum[band]
    substrate_index = 1.5046 + 0.0042 / np.square(wavelength_nm / 1000.0)
    use_arc = arc_index if glass_type == "smooth_arc" else None
    total_weight = float(np.trapezoid(spectrum, wavelength_nm))
    incidence_grid = np.linspace(0.0, 89.0, 901)
    integral = np.zeros(len(incidence_grid), dtype=float)
    chunk_size = 256
    for start in range(0, len(wavelength_nm) - 1, chunk_size):
        stop = min(start + chunk_size + 1, len(wavelength_nm))
        wl_chunk = wavelength_nm[start:stop]
        rho = _layered_reflectance(
            incidence_grid,
            wl_chunk,
            substrate_index[start:stop],
            use_arc,
            arc_design_wavelength_nm,
        )
        integral += np.trapezoid(
            rho * spectrum[None, start:stop], wl_chunk, axis=1
        )
    return incidence_grid, np.clip(integral / total_weight, 0.0, 1.0)


def solar_weighted_reflectivity(
    incidence_deg: float,
    array: PanelArray,
) -> float:
    return float(
        solar_weighted_reflectivity_array(
            np.asarray(incidence_deg, dtype=np.float64),
            array,
        )
    )


def solar_weighted_reflectivity_array(
    incidence_deg: np.ndarray,
    array: PanelArray,
) -> np.ndarray:
    grid, curve = _solar_weighted_curve(
        array.glass_type,
        array.glass_index,
        array.design_wavelength_nm,
    )
    return np.interp(
        np.clip(np.asarray(incidence_deg, dtype=np.float64), 0.0, 89.0),
        grid,
        curve,
    )


def _risk_group(value: float, limits: tuple[float, float, float]) -> str:
    exempt, group_1, group_2 = limits
    if value > group_2:
        return "RG3"
    if value > group_1:
        return "RG2"
    if value > exempt:
        return "RG1"
    return "Exempt"


def _blue_averaging_angle_rad(duration_s: float) -> float:
    duration = max(float(duration_s), 0.0)
    if duration < 10.0:
        return min(
            IEC_SMALL_SOURCE_RAD,
            max(
                IEC_ALPHA_MIN_RAD,
                IEC_SMALL_SOURCE_RAD * math.sqrt(duration / 10.0),
            ),
        )
    if duration < 100.0:
        return IEC_SMALL_SOURCE_RAD
    if duration < IEC_BLUE_EXEMPT_DURATION_S:
        return min(
            IEC_ALPHA_MAX_RAD,
            IEC_SMALL_SOURCE_RAD * math.sqrt(duration / 100.0),
        )
    return IEC_ALPHA_MAX_RAD


def _blue_radiance_averaged_w_sr_m2(
    blue_radiance_w_sr_m2: float,
    alpha_rad: float,
    duration_s: float,
) -> float:
    averaging_angle = _blue_averaging_angle_rad(duration_s)
    dilution = min(1.0, (alpha_rad / averaging_angle) ** 2)
    return blue_radiance_w_sr_m2 * dilution


def _blue_light_assessment(
    *,
    alpha_rad: float,
    blue_radiance_w_sr_m2: float,
    blue_irradiance_w_m2: float,
) -> tuple[str, float | None, str]:
    if alpha_rad < IEC_SMALL_SOURCE_RAD:
        risk = _risk_group(
            blue_irradiance_w_m2,
            (
                IEC_BLUE_SMALL_STEADY_LIMIT_W_M2,
                IEC_BLUE_SMALL_STEADY_LIMIT_W_M2,
                400.0,
            ),
        )
        tmax = (
            IEC_BLUE_SMALL_DOSE_J_M2 / blue_irradiance_w_m2
            if blue_irradiance_w_m2 > IEC_BLUE_SMALL_STEADY_LIMIT_W_M2
            else None
        )
        return risk, tmax, "small_source_irradiance"

    radiance_at_exempt_duration = _blue_radiance_averaged_w_sr_m2(
        blue_radiance_w_sr_m2,
        alpha_rad,
        IEC_BLUE_EXEMPT_DURATION_S,
    )
    radiance_at_group_1_duration = _blue_radiance_averaged_w_sr_m2(
        blue_radiance_w_sr_m2,
        alpha_rad,
        IEC_BLUE_RG1_DURATION_S,
    )
    radiance_at_group_2_duration = _blue_radiance_averaged_w_sr_m2(
        blue_radiance_w_sr_m2,
        alpha_rad,
        IEC_BLUE_RG2_DURATION_S,
    )
    if radiance_at_exempt_duration <= IEC_BLUE_EXEMPT_RADIANCE_W_SR_M2:
        risk = "Exempt"
    elif radiance_at_group_1_duration <= IEC_BLUE_RG1_RADIANCE_W_SR_M2:
        risk = "RG1"
    elif radiance_at_group_2_duration <= IEC_BLUE_RG2_RADIANCE_W_SR_M2:
        risk = "RG2"
    else:
        risk = "RG3"

    if radiance_at_exempt_duration <= IEC_BLUE_EXEMPT_RADIANCE_W_SR_M2:
        return risk, None, "extended_source_radiance"

    lower = 0.0
    upper = IEC_BLUE_EXEMPT_DURATION_S
    for _ in range(64):
        midpoint = (lower + upper) / 2.0
        radiance = _blue_radiance_averaged_w_sr_m2(
            blue_radiance_w_sr_m2,
            alpha_rad,
            midpoint,
        )
        if radiance * midpoint <= IEC_BLUE_TMAX_FACTOR:
            lower = midpoint
        else:
            upper = midpoint
    return risk, lower, "extended_source_radiance"


def evaluate_glare(
    *,
    dni_w_m2: float,
    incidence_deg: float,
    transmittance: float,
    distance_m: float,
    width_m: float,
    height_m: float,
    array: PanelArray,
    abs_cos_ref: float = 1.0,
    reflectivity: float | None = None,
) -> dict:
    if reflectivity is None:
        reflectivity = solar_weighted_reflectivity(incidence_deg, array)
    irradiance_w_m2 = dni_w_m2 * reflectivity * transmittance
    alpha_width = np.clip(
        width_m * max(abs_cos_ref, 0.0) / max(distance_m, 1.0),
        IEC_ALPHA_MIN_RAD,
        IEC_ALPHA_MAX_RAD,
    )
    alpha_height = np.clip(height_m / max(distance_m, 1.0), IEC_ALPHA_MIN_RAD, IEC_ALPHA_MAX_RAD)
    alpha = float((alpha_width + alpha_height) / 2.0)
    radiance = float(irradiance_w_m2 / SUN_SOLID_ANGLE_SR)
    weights = spectral_weight_factors()
    thermal_radiance = float(radiance * weights["k_thermal_iec"])
    blue_radiance = float(radiance * weights["k_blue"])
    blue_irradiance = float(irradiance_w_m2 * weights["k_blue"])
    risk_thermal = _risk_group(
        thermal_radiance,
        (
            IEC_THERMAL_ELV_FACTOR / alpha,
            IEC_THERMAL_ELV_FACTOR / alpha,
            71_000.0 / alpha,
        ),
    )
    risk_blue, blue_tmax, blue_branch = _blue_light_assessment(
        alpha_rad=alpha,
        blue_radiance_w_sr_m2=blue_radiance,
        blue_irradiance_w_m2=blue_irradiance,
    )
    risk_eye = max((risk_thermal, risk_blue), key=_RISK_RANK.__getitem__)
    thermal_tmax = float((
        IEC_THERMAL_TMAX_FACTOR / max(thermal_radiance * alpha, 1e-12)
    ) ** 4)
    icnirp_radiance = float(radiance * weights["k_thermal_icnirp"])
    icnirp_elv = ICNIRP_THERMAL_ELV_FACTOR / alpha
    icnirp_ratio = float(icnirp_radiance / icnirp_elv)
    return {
        "iec_reflectivity": float(reflectivity),
        "iec_reflected_irradiance_w_m2": irradiance_w_m2,
        "iec_atmospheric_transmittance": float(transmittance),
        "iec_distance_m": float(distance_m),
        "iec_alpha_rad": alpha,
        "iec_radiance_w_sr_m2": radiance,
        "iec_thermal_radiance_w_sr_m2": thermal_radiance,
        "iec_blue_radiance_w_sr_m2": blue_radiance,
        "iec_blue_irradiance_w_m2": blue_irradiance,
        "iec_blue_branch": blue_branch,
        "iec_risk_thermal": risk_thermal,
        "iec_risk_blue": risk_blue,
        "iec_risk_eye": risk_eye,
        "iec_tmax_thermal_s": thermal_tmax,
        "iec_tmax_blue_s": blue_tmax,
        "iec_tmax_blue_status": "finite" if blue_tmax is not None else "unbounded",
        "icnirp_thermal_radiance_w_sr_m2": icnirp_radiance,
        "icnirp_thermal_elv_w_sr_m2": float(icnirp_elv),
        "icnirp_thermal_elv_ratio": icnirp_ratio,
        "icnirp_thermal_elv_exceeded": bool(icnirp_ratio > 1.0),
    }
