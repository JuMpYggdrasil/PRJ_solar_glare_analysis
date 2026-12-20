import numpy as np
import pytest

from solar_glare.calculation.vectors import (
    panel_normal_enu,
    reflected_direction_enu,
    sun_direction_enu,
)


def test_sun_azimuth_uses_north_clockwise_convention():
    np.testing.assert_allclose(sun_direction_enu(0, 0), [0, 1, 0], atol=1e-12)
    np.testing.assert_allclose(sun_direction_enu(90, 0), [1, 0, 0], atol=1e-12)


def test_flat_surface_reflection_leaves_upper_surface_upward():
    sun = sun_direction_enu(180, 30)
    reflected = reflected_direction_enu(sun, panel_normal_enu(0, 0))
    np.testing.assert_allclose(reflected, [0, np.cos(np.deg2rad(30)), 0.5], atol=1e-12)


def test_reflection_rejects_zero_direction():
    with pytest.raises(ValueError, match="must not be zero"):
        reflected_direction_enu(np.zeros(3), np.array([0, 0, 1]))
