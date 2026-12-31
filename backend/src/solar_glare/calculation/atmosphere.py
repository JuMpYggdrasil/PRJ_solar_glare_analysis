from functools import lru_cache
from pathlib import Path

import numpy as np


REFERENCE_SPECTRUM_PATH = (
    Path(__file__).parent.parent / "data" / "IEC60904-3_2019_Table1.csv"
)


@lru_cache(maxsize=1)
def _solar_spectrum_band() -> tuple[np.ndarray, np.ndarray]:
    data = np.genfromtxt(REFERENCE_SPECTRUM_PATH, delimiter=",", skip_header=1)
    if data.ndim != 2 or data.shape[1] < 5 or data.shape[0] < 2:
        raise ValueError(f"Invalid IEC reference spectrum: {REFERENCE_SPECTRUM_PATH}")
    selected = (data[:, 0] >= 320.0) & (data[:, 0] <= 2500.0)
    wavelength_nm = data[selected, 0]
    spectrum = data[selected, 4]
    if len(wavelength_nm) < 2 or float(np.trapezoid(spectrum, wavelength_nm)) <= 0:
        raise ValueError("Reference spectrum band has no positive irradiance")
    return wavelength_nm, spectrum


@lru_cache(maxsize=512)
def spectral_beer_lambert_transmittance(
    distance_m: float,
    visibility_km: float,
) -> float:
    wavelength_nm, spectrum = _solar_spectrum_band()
    if visibility_km > 50:
        exponent = 1.6
    elif visibility_km > 6:
        exponent = 1.3
    elif visibility_km > 1.2:
        exponent = 0.585 * visibility_km ** (1.0 / 3.0)
    else:
        exponent = 0.0
    extinction = (
        3.91
        / visibility_km
        * np.power(wavelength_nm / 550.0, -exponent)
    )
    spectral_transmittance = np.exp(-extinction * distance_m / 1000.0)
    transmitted = float(
        np.trapezoid(spectrum * spectral_transmittance, wavelength_nm)
    )
    incident = float(np.trapezoid(spectrum, wavelength_nm))
    return min(max(transmitted / incident, 0.0), 1.0)
