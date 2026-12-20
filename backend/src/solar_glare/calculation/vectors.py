import math

import numpy as np
from numpy.typing import NDArray

Vector3 = NDArray[np.float64]


def _unit(vector: Vector3, name: str) -> Vector3:
    result = np.asarray(vector, dtype=np.float64)
    if result.ndim < 1 or result.shape[-1] != 3 or not np.isfinite(result).all():
        raise ValueError(f"{name} must contain finite 3D vector(s)")
    length = np.linalg.norm(result, axis=-1, keepdims=True)
    if np.any(length <= 0):
        raise ValueError(f"{name} must not be zero")
    return result / length


def sun_direction_enu(azimuth_deg: float, elevation_deg: float) -> Vector3:
    """Return a unit vector pointing from a surface toward the sun in ENU."""
    azimuth_values = np.asarray(azimuth_deg, dtype=np.float64)
    elevation_values = np.asarray(elevation_deg, dtype=np.float64)
    if not np.isfinite(azimuth_values).all() or not np.isfinite(elevation_values).all():
        raise ValueError("Sun angles must be finite")
    azimuth, elevation = np.deg2rad(azimuth_values % 360.0), np.deg2rad(elevation_values)
    if azimuth_values.ndim == 0 and elevation_values.ndim == 0:
        horizontal = math.cos(elevation)
        return np.array(
            [
                horizontal * math.sin(azimuth),
                horizontal * math.cos(azimuth),
                math.sin(elevation),
            ],
            dtype=np.float64,
        )
    azimuth, elevation = np.broadcast_arrays(azimuth, elevation)
    horizontal = np.cos(elevation)
    return np.column_stack(
        (horizontal * np.sin(azimuth), horizontal * np.cos(azimuth), np.sin(elevation))
    ).astype(np.float64)


def panel_normal_enu(azimuth_deg: float, tilt_deg: float) -> Vector3:
    """Return the outward normal for a plane whose azimuth is measured clockwise from north."""
    if not math.isfinite(azimuth_deg) or not math.isfinite(tilt_deg):
        raise ValueError("Panel angles must be finite")
    if not 0 <= tilt_deg <= 90:
        raise ValueError("Panel tilt must be between 0 and 90 degrees")
    azimuth = math.radians(azimuth_deg % 360.0)
    tilt = math.radians(tilt_deg)
    return np.array(
        [
            math.sin(tilt) * math.sin(azimuth),
            math.sin(tilt) * math.cos(azimuth),
            math.cos(tilt),
        ],
        dtype=np.float64,
    )


def reflected_direction_enu(sun_toward_vector: Vector3, surface_normal: Vector3) -> Vector3:
    """Reflect the incoming sun ray using r = 2(s·n)n − s."""
    sun = _unit(sun_toward_vector, "Sun direction")
    normal = _unit(surface_normal, "Surface normal")
    if normal.ndim != 1:
        raise ValueError("Surface normal must be a single 3D vector")
    projection = np.sum(sun * normal, axis=-1, keepdims=True)
    return _unit(2.0 * projection * normal - sun, "Reflected direction")
