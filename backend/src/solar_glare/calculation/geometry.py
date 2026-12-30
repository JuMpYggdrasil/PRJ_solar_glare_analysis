import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from solar_glare.calculation.vectors import panel_normal_enu

Vector3 = NDArray[np.float64]
EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class PanelHitGeometry:
    panel_center: Vector3
    receptor: Vector3
    normal: Vector3
    width_axis: Vector3
    length_axis: Vector3
    width_m: float
    length_m: float
    numerator: float
    center_sun_direction: Vector3
    corner_sun_directions: NDArray[np.float64]
    angular_span: float


def prepare_panel_hit_geometry(
    receptor_enu: Vector3,
    panel_center_enu: Vector3,
    normal: Vector3,
    width_axis: Vector3,
    length_axis: Vector3,
    width_m: float,
    length_m: float,
) -> PanelHitGeometry:
    corners = np.array(
        [
            panel_center_enu + width_axis * width_m / 2 + length_axis * length_m / 2,
            panel_center_enu - width_axis * width_m / 2 + length_axis * length_m / 2,
            panel_center_enu - width_axis * width_m / 2 - length_axis * length_m / 2,
            panel_center_enu + width_axis * width_m / 2 - length_axis * length_m / 2,
        ]
    )
    center_to_receptor = receptor_enu - panel_center_enu
    center_distance = float(np.linalg.norm(center_to_receptor))
    center_direction = center_to_receptor / center_distance
    corner_directions = receptor_enu - corners
    corner_directions /= np.linalg.norm(corner_directions, axis=1, keepdims=True)
    center_sun_direction = _reflect_direction(center_direction, normal)
    corner_sun_directions = _reflect_direction(corner_directions, normal)
    angular_span = float(
        np.max(
            np.arccos(
                np.clip(corner_sun_directions @ center_sun_direction, -1.0, 1.0)
            )
        )
    )
    return PanelHitGeometry(
        panel_center=panel_center_enu,
        receptor=receptor_enu,
        normal=normal,
        width_axis=width_axis,
        length_axis=length_axis,
        width_m=width_m,
        length_m=length_m,
        numerator=float(np.dot(panel_center_enu - receptor_enu, normal)),
        center_sun_direction=center_sun_direction,
        corner_sun_directions=corner_sun_directions,
        angular_span=angular_span,
    )


def enu_from_latlon(
    reference_latitude_deg: float,
    reference_longitude_deg: float,
    latitude_deg: float,
    longitude_deg: float,
    elevation_m: float,
) -> Vector3:
    reference_latitude = math.radians(reference_latitude_deg)
    latitude = math.radians(latitude_deg)
    longitude_delta = math.radians(longitude_deg - reference_longitude_deg)
    latitude_delta = latitude - reference_latitude
    east = EARTH_RADIUS_M * math.cos(reference_latitude) * longitude_delta
    north = EARTH_RADIUS_M * latitude_delta
    return np.array([east, north, elevation_m], dtype=np.float64)


def panel_axes_enu(azimuth_deg: float, tilt_deg: float) -> tuple[Vector3, Vector3, Vector3]:
    normal = panel_normal_enu(azimuth_deg, tilt_deg)
    up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    width_axis = up - np.dot(up, normal) * normal
    width_length = float(np.linalg.norm(width_axis))
    if width_length <= 1e-12:
        width_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    else:
        width_axis /= width_length
    length_axis = np.cross(normal, width_axis)
    length_axis /= np.linalg.norm(length_axis)
    return normal, width_axis, length_axis


def finite_panel_hit_mask(
    receptor_enu: Vector3,
    panel_center_enu: Vector3,
    normal: Vector3,
    width_axis: Vector3,
    length_axis: Vector3,
    width_m: float,
    length_m: float,
    reflected_directions: NDArray[np.float64],
    maximum_angular_radius_rad: float,
) -> tuple[NDArray[np.bool_], NDArray[np.float64]]:
    """Test whether reflected directions fall within the angularly expanded panel."""
    geometry = prepare_panel_hit_geometry(
        receptor_enu,
        panel_center_enu,
        normal,
        width_axis,
        length_axis,
        width_m,
        length_m,
    )
    return finite_panel_hit_mask_prepared(
        geometry,
        reflected_directions,
        maximum_angular_radius_rad,
    )


def finite_panel_hit_mask_prepared(
    geometry: PanelHitGeometry,
    reflected_directions: NDArray[np.float64],
    maximum_angular_radius_rad: float,
) -> tuple[NDArray[np.bool_], NDArray[np.float64]]:
    """Test reflected directions using geometry independent of the time sample."""
    toward_panel = -reflected_directions
    denominator = toward_panel @ geometry.normal
    distance = np.full(len(reflected_directions), np.nan, dtype=np.float64)
    valid_plane = np.abs(denominator) > 1e-12
    distance[valid_plane] = geometry.numerator / denominator[valid_plane]
    valid = valid_plane & (distance > 0) & np.isfinite(distance)
    intersections = (
        geometry.receptor
        + toward_panel * np.nan_to_num(distance)[:, None]
    )
    relative = intersections - geometry.panel_center
    across = relative @ geometry.width_axis
    along = relative @ geometry.length_axis
    hit_points = (
        geometry.panel_center
        + np.clip(
            across,
            -geometry.width_m / 2.0,
            geometry.width_m / 2.0,
        )[:, None] * geometry.width_axis
        + np.clip(
            along,
            -geometry.length_m / 2.0,
            geometry.length_m / 2.0,
        )[:, None] * geometry.length_axis
    )

    reflected = reflected_directions / np.linalg.norm(
        reflected_directions, axis=1, keepdims=True
    )
    sun_directions = _reflect_direction(reflected, geometry.normal)
    candidate = (
        sun_directions @ geometry.center_sun_direction
        >= math.cos(geometry.angular_span + maximum_angular_radius_rad)
    )
    candidate_indices = np.flatnonzero(valid & candidate)
    hits = np.zeros(len(reflected), dtype=bool)
    if candidate_indices.size:
        hits[candidate_indices] = _spherical_rectangle_hit_mask(
            sun_directions[candidate_indices],
            geometry.corner_sun_directions,
            maximum_angular_radius_rad,
        )
    return hits, hit_points


def spherical_direction_candidate_indices(
    direction_index: cKDTree | None,
    center_direction: Vector3,
    angular_radius_rad: float,
    incidence_cosine: NDArray[np.float64],
) -> NDArray[np.int64]:
    if direction_index is None:
        return np.empty(0, dtype=np.int64)
    chord_radius = 2.0 * math.sin(
        min(max(angular_radius_rad, 0.0), math.pi) / 2.0
    )
    candidates = np.asarray(
        direction_index.query_ball_point(
            center_direction,
            chord_radius + 1e-12,
        ),
        dtype=np.int64,
    )
    if candidates.size:
        candidates = np.sort(candidates[incidence_cosine[candidates] > 0])
    return candidates


def partitioned_spherical_direction_candidate_indices(
    direction_index: cKDTree | None,
    geometries: list[PanelHitGeometry],
    angular_radius_rad: float,
    incidence_cosine: NDArray[np.float64],
) -> NDArray[np.int64]:
    if direction_index is None or not geometries:
        return np.empty(0, dtype=np.int64)
    candidate_sets = [
        spherical_direction_candidate_indices(
            direction_index,
            geometry.center_sun_direction,
            geometry.angular_span + angular_radius_rad,
            incidence_cosine,
        )
        for geometry in geometries
    ]
    nonempty = [candidate for candidate in candidate_sets if candidate.size]
    if not nonempty:
        return np.empty(0, dtype=np.int64)
    return np.unique(np.concatenate(nonempty))


def _reflect_direction(direction: NDArray[np.float64], normal: Vector3) -> NDArray[np.float64]:
    return 2.0 * (direction @ normal)[..., None] * normal - direction


def _spherical_rectangle_hit_mask(
    sun_directions: NDArray[np.float64],
    corners: NDArray[np.float64],
    angular_radius_rad: float,
) -> NDArray[np.bool_]:
    centroid = corners.sum(axis=0)
    centroid_length = float(np.linalg.norm(centroid))
    if centroid_length <= 1e-12:
        return sun_directions @ corners[0] >= math.cos(angular_radius_rad)
    centroid /= centroid_length

    inside = np.ones(len(sun_directions), dtype=bool)
    edge_distance = np.full(len(sun_directions), np.inf)
    for index in range(4):
        first = corners[index]
        second = corners[(index + 1) % 4]
        edge_normal = np.cross(first, second)
        edge_length = float(np.linalg.norm(edge_normal))
        if edge_length <= 1e-12:
            continue
        edge_normal /= edge_length
        if np.dot(edge_normal, centroid) < 0:
            edge_normal = -edge_normal

        signed_distance = sun_directions @ edge_normal
        inside &= signed_distance >= 0
        foot = sun_directions - signed_distance[:, None] * edge_normal
        foot_length = np.linalg.norm(foot, axis=1)
        valid_foot = foot_length > 1e-12
        foot[valid_foot] /= foot_length[valid_foot, None]
        foot[~valid_foot] = 0
        dot_edge = float(np.dot(first, second))
        on_arc = (
            valid_foot
            & (foot @ first >= dot_edge - 1e-9)
            & (foot @ second >= dot_edge - 1e-9)
        )
        plane_distance = np.abs(np.arcsin(np.clip(signed_distance, -1.0, 1.0)))
        first_distance = np.arccos(
            np.clip(sun_directions @ first, -1.0, 1.0)
        )
        second_distance = np.arccos(
            np.clip(sun_directions @ second, -1.0, 1.0)
        )
        distance = np.where(
            on_arc,
            plane_distance,
            np.minimum(first_distance, second_distance),
        )
        edge_distance = np.minimum(edge_distance, distance)

    return inside | (edge_distance <= angular_radius_rad)


def ray_mesh_occluded(
    origin: Vector3,
    direction: Vector3,
    triangles: NDArray[np.float64],
    maximum_distance_m: float = math.inf,
) -> bool:
    """Return whether a ray intersects any triangle before its endpoint."""
    if len(triangles) == 0:
        return False
    ray = np.asarray(direction, dtype=np.float64)
    ray_length = float(np.linalg.norm(ray))
    if not math.isfinite(ray_length) or ray_length <= 0:
        raise ValueError("Ray direction must be a finite nonzero vector")
    ray = ray / ray_length

    edge_one = triangles[:, 1] - triangles[:, 0]
    edge_two = triangles[:, 2] - triangles[:, 0]
    p_vector = np.cross(np.broadcast_to(ray, edge_two.shape), edge_two)
    determinant = np.einsum("ij,ij->i", edge_one, p_vector)
    non_parallel = np.abs(determinant) > 1e-10
    inverse = np.zeros_like(determinant)
    inverse[non_parallel] = 1.0 / determinant[non_parallel]

    offset = origin - triangles[:, 0]
    u = np.einsum("ij,ij->i", offset, p_vector) * inverse
    q_vector = np.cross(offset, edge_one)
    v = np.einsum("ij,j->i", q_vector, ray) * inverse
    ray_distance = np.einsum("ij,ij->i", edge_two, q_vector) * inverse

    intersects = (
        non_parallel
        & (u >= 0)
        & (v >= 0)
        & (u + v <= 1)
        & (ray_distance > 1e-5)
        & (ray_distance < maximum_distance_m - 1e-5)
    )
    return bool(np.any(intersects))


def ray_mesh_occluded_batch(
    origins: NDArray[np.float64],
    directions: NDArray[np.float64],
    triangles: NDArray[np.float64],
    maximum_distance_m: float | NDArray[np.float64] = math.inf,
) -> NDArray[np.bool_]:
    """Return mesh occlusion for aligned rays, processing a bounded ray batch."""
    origins = np.asarray(origins, dtype=np.float64)
    directions = np.asarray(directions, dtype=np.float64)
    if origins.ndim != 2 or origins.shape[1] != 3:
        raise ValueError("Ray origins must have shape (n, 3)")
    if directions.shape != origins.shape:
        raise ValueError("Ray directions must align with ray origins")
    ray_lengths = np.linalg.norm(directions, axis=1)
    if not np.isfinite(ray_lengths).all() or np.any(ray_lengths <= 0):
        raise ValueError("Ray directions must be finite nonzero vectors")
    if len(triangles) == 0:
        return np.zeros(len(origins), dtype=bool)

    rays = directions / ray_lengths[:, None]
    edge_one = triangles[:, 1] - triangles[:, 0]
    edge_two = triangles[:, 2] - triangles[:, 0]
    maximum_distances = np.broadcast_to(
        np.asarray(maximum_distance_m, dtype=np.float64),
        (len(origins),),
    )
    result = np.zeros(len(origins), dtype=bool)
    ray_block_size = 256
    for start in range(0, len(rays), ray_block_size):
        stop = min(start + ray_block_size, len(rays))
        block_rays = rays[start:stop]
        p_vector = np.cross(
            block_rays[:, None, :],
            edge_two[None, :, :],
        )
        determinant = np.einsum("ti,rti->rt", edge_one, p_vector)
        non_parallel = np.abs(determinant) > 1e-10
        inverse = np.zeros_like(determinant)
        inverse[non_parallel] = 1.0 / determinant[non_parallel]
        offset = origins[start:stop, None, :] - triangles[None, :, 0]
        u = np.einsum("rti,rti->rt", offset, p_vector) * inverse
        q_vector = np.cross(offset, edge_one[None, :, :])
        v = np.einsum("rti,ri->rt", q_vector, block_rays) * inverse
        ray_distance = np.einsum(
            "ti,rti->rt",
            edge_two,
            q_vector,
        ) * inverse
        intersects = (
            non_parallel
            & (u >= 0)
            & (v >= 0)
            & (u + v <= 1)
            & (ray_distance > 1e-5)
            & (
                ray_distance
                < maximum_distances[start:stop, None] - 1e-5
            )
        )
        result[start:stop] = np.any(intersects, axis=1)
    return result
