import json
from importlib.resources import files

import numpy as np
import pytest

from solar_glare.calculation.iec62471 import (
    _blue_averaging_angle_rad,
    _blue_light_assessment,
    _icnirp_thermal_weight,
    evaluate_glare,
    evaluate_glare_batch,
    solar_weighted_reflectivity_array,
    solar_weighted_reflectivity,
    spectral_weight_factors,
)
from solar_glare.domain.studies import PanelArray


def _synthetic_panel():
    return PanelArray.model_validate({
        "id": "panel-1",
        "latitude_deg": 0,
        "longitude_deg": 0,
        "length_m": 100,
        "width_m": 2,
        "height_agl_m": 10,
        "azimuth_deg": 180,
        "tilt_deg": 15,
        "glass_type": "smooth_arc",
        "glass_index": 1.3,
        "design_wavelength_nm": 600,
    })


def test_spectral_weight_factors_use_their_defined_spectral_bands():
    factors = spectral_weight_factors()

    assert np.isclose(factors["k_blue"], 0.08584629306069928, rtol=1e-12)
    assert np.isclose(factors["k_thermal_iec"], 1.290393363694936, rtol=1e-12)
    assert np.isclose(
        factors["k_thermal_icnirp"], 0.5863030882172622, rtol=1e-12
    )


def test_reference_spectrum_is_a_packaged_resource(monkeypatch, tmp_path):
    spectrum = files("solar_glare").joinpath(
        "data", "IEC60904-3_2019_Table1.csv"
    )
    assert spectrum.is_file()

    monkeypatch.chdir(tmp_path)
    spectral_weight_factors.cache_clear()
    assert spectral_weight_factors()["k_blue"] > 0


def test_icnirp_thermal_weight_is_zero_outside_guideline_band():
    wavelengths = np.array([300.0, 379.0, 380.0, 600.0, 1400.0, 1401.0])

    assert np.allclose(
        _icnirp_thermal_weight(wavelengths),
        [0.0, 0.0, 0.01, 1.0, 0.02, 0.0],
    )


def test_blue_averaging_angle_uses_duration_dependent_fields_of_view():
    assert np.isclose(_blue_averaging_angle_rad(0.25), 0.011 * np.sqrt(0.25 / 10.0))
    assert _blue_averaging_angle_rad(10.0) == 0.011
    assert _blue_averaging_angle_rad(100.0) == 0.011
    assert _blue_averaging_angle_rad(10_000.0) == 0.1
    assert _blue_averaging_angle_rad(20_000.0) == 0.1


def test_small_source_blue_light_uses_irradiance_duration_branches():
    no_limit = _blue_light_assessment(
        alpha_rad=0.0109,
        blue_radiance_w_sr_m2=10_000.0,
        blue_irradiance_w_m2=1.0,
    )
    finite_limit = _blue_light_assessment(
        alpha_rad=0.0109,
        blue_radiance_w_sr_m2=10_000.0,
        blue_irradiance_w_m2=2.0,
    )
    rg3_limit = _blue_light_assessment(
        alpha_rad=0.0109,
        blue_radiance_w_sr_m2=10_000.0,
        blue_irradiance_w_m2=401.0,
    )

    assert no_limit == ("Exempt", None, "small_source_irradiance")
    assert finite_limit == ("RG2", 50.0, "small_source_irradiance")
    assert rg3_limit[0] == "RG3"
    assert rg3_limit[1] == 100.0 / 401.0


def test_extended_source_blue_light_uses_averaged_radiance_and_long_limit():
    risk, tmax, branch = _blue_light_assessment(
        alpha_rad=0.02,
        blue_radiance_w_sr_m2=3_000.0,
        blue_irradiance_w_m2=0.5,
    )
    unbounded = _blue_light_assessment(
        alpha_rad=0.02,
        blue_radiance_w_sr_m2=2_000.0,
        blue_irradiance_w_m2=0.5,
    )

    assert risk == "RG1"
    assert tmax == pytest.approx(8_333.333333, rel=1e-6)
    assert branch == "extended_source_radiance"
    assert unbounded == ("Exempt", None, "extended_source_radiance")
    assert _blue_light_assessment(
        alpha_rad=0.011,
        blue_radiance_w_sr_m2=2_000.0,
        blue_irradiance_w_m2=0.5,
    )[2] == "extended_source_radiance"


def test_solar_weighted_reflectance_is_bounded_and_increases_at_grazing():
    panel = _synthetic_panel()
    normal = solar_weighted_reflectivity(0, panel)
    grazing = solar_weighted_reflectivity(85, panel)
    assert 0 <= normal < grazing <= 1


def test_batched_reflectance_exactly_matches_scalar_values():
    panel = _synthetic_panel()
    incidence = np.array([0.0, 1e-12, 12.345, 45.0, 89.0, 100.0])
    expected = np.array(
        [solar_weighted_reflectivity(value, panel) for value in incidence]
    )

    np.testing.assert_array_equal(
        solar_weighted_reflectivity_array(incidence, panel),
        expected,
    )


def test_precomputed_reflectivity_preserves_complete_result():
    panel = _synthetic_panel()
    inputs = {
        "dni_w_m2": 735.5,
        "incidence_deg": 47.25,
        "transmittance": 0.83,
        "distance_m": 1234.5,
        "width_m": 2,
        "height_m": 100,
        "array": panel,
        "abs_cos_ref": 0.72,
    }
    expected = evaluate_glare(**inputs)
    actual = evaluate_glare(
        **inputs,
        reflectivity=solar_weighted_reflectivity(
            inputs["incidence_deg"],
            panel,
        ),
    )

    assert actual == expected


def test_batched_glare_matches_scalar_results_exactly():
    panel = _synthetic_panel()
    inputs = {
        "dni_w_m2": np.array([0.0, 20.0, 735.5, 950.0, 1100.0]),
        "incidence_deg": np.array([0.0, 12.3, 47.25, 72.1, 89.0]),
        "transmittance": np.array([1.0, 0.91, 0.83, 0.62, 0.4]),
        "distance_m": np.array([10.0, 100.0, 1234.5, 3000.0, 8000.0]),
        "abs_cos_ref": np.array([0.01, 0.25, 0.72, 0.93, 1.0]),
    }
    reflectivity = solar_weighted_reflectivity_array(
        inputs["incidence_deg"],
        panel,
    )
    expected = [
        evaluate_glare(
            dni_w_m2=float(inputs["dni_w_m2"][index]),
            incidence_deg=float(inputs["incidence_deg"][index]),
            transmittance=float(inputs["transmittance"][index]),
            distance_m=float(inputs["distance_m"][index]),
            width_m=2,
            height_m=100,
            array=panel,
            abs_cos_ref=float(inputs["abs_cos_ref"][index]),
            reflectivity=float(reflectivity[index]),
        )
        for index in range(len(reflectivity))
    ]

    actual = evaluate_glare_batch(
        **inputs,
        width_m=2,
        height_m=100,
        array=panel,
        reflectivity=reflectivity,
    )

    assert actual == expected


def test_zero_irradiance_has_no_blue_exposure_limit_and_serializes():
    result = evaluate_glare(
        dni_w_m2=0,
        incidence_deg=30,
        transmittance=1,
        distance_m=1000,
        width_m=2,
        height_m=100,
        array=_synthetic_panel(),
    )

    assert result["iec_risk_eye"] == "Exempt"
    assert result["iec_thermal_radiance_w_sr_m2"] == 0
    assert result["iec_blue_branch"] == "extended_source_radiance"
    assert result["iec_tmax_blue_status"] == "unbounded"
    assert result["iec_tmax_blue_s"] is None
    assert result["icnirp_thermal_elv_exceeded"] is False
    json.dumps(result)
