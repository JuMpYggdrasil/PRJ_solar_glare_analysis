import math

import numpy as np
from scipy.spatial import cKDTree

from solar_glare.calculation.geometry import (
    finite_panel_hit_mask,
    finite_panel_hit_mask_prepared,
    panel_axes_enu,
    partitioned_spherical_direction_candidate_indices,
    prepare_panel_hit_geometry,
    ray_mesh_occluded_batch,
    ray_mesh_occluded,
    spherical_direction_candidate_indices,
)
from solar_glare.calculation.vectors import (
    panel_normal_enu,
    reflected_direction_enu,
    sun_direction_enu,
)


def test_panel_length_axis_is_perpendicular_to_facing_azimuth():
    azimuth_deg = 98.0
    tilt_deg = 15.0
    azimuth = math.radians(azimuth_deg)
    normal, width_axis, length_axis = panel_axes_enu(azimuth_deg, tilt_deg)
    expected_length_axis = np.array([math.cos(azimuth), -math.sin(azimuth), 0.0])

    np.testing.assert_allclose(normal, panel_normal_enu(azimuth_deg, tilt_deg))
    np.testing.assert_allclose(length_axis, expected_length_axis, atol=1e-12)
    assert abs(float(np.dot(width_axis, normal))) < 1e-12
    assert abs(float(np.dot(width_axis, length_axis))) < 1e-12


def test_finite_panel_intersection_distinguishes_center_from_outside_rectangle():
    normal = np.array([0.0, 0.0, 1.0])
    width_axis = np.array([1.0, 0.0, 0.0])
    length_axis = np.array([0.0, 1.0, 0.0])

    center_hit, _ = finite_panel_hit_mask(
        np.array([0.0, 0.0, 10.0]),
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        2.0,
        2.0,
        np.array([[0.0, 0.0, 1.0]]),
        0.001,
    )
    outside_hit, _ = finite_panel_hit_mask(
        np.array([0.0, 0.0, 10.0]),
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        2.0,
        2.0,
        np.array([[0.5, 0.0, math.sqrt(0.75)]]),
        0.001,
    )

    assert center_hit.tolist() == [True]
    assert outside_hit.tolist() == [False]


def test_prepared_panel_geometry_matches_original_call():
    receptor = np.array([14.0, -37.0, 1000.0])
    center = np.array([1.0, 2.0, 3.0])
    normal, width_axis, length_axis = panel_axes_enu(98.0, 15.0)
    directions = np.array(
        [
            [0.3, 0.4, 0.866],
            [-0.2, 0.9, 0.387],
            [0.1, -0.8, 0.592],
        ]
    )
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)

    expected = finite_panel_hit_mask(
        receptor,
        center,
        normal,
        width_axis,
        length_axis,
        20.0,
        400.0,
        directions,
        0.00465,
    )
    prepared = finite_panel_hit_mask_prepared(
        prepare_panel_hit_geometry(
            receptor,
            center,
            normal,
            width_axis,
            length_axis,
            20.0,
            400.0,
        ),
        directions,
        0.00465,
    )

    np.testing.assert_array_equal(prepared[0], expected[0])
    np.testing.assert_allclose(prepared[1], expected[1], rtol=0, atol=0)


def test_spatial_candidate_index_preserves_exact_panel_hit_indices():
    rng = np.random.default_rng(17)
    azimuth_deg = rng.uniform(0.0, 360.0, 2500)
    elevation_deg = rng.uniform(-10.0, 85.0, 2500)
    sun_directions = sun_direction_enu(azimuth_deg, elevation_deg)
    normal, width_axis, length_axis = panel_axes_enu(98.0, 15.0)
    reflected_directions = reflected_direction_enu(sun_directions, normal)
    geometry = prepare_panel_hit_geometry(
        np.array([1200.0, -2400.0, 40.0]),
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        2.0,
        4890.0,
    )
    beam_radius = 0.00465
    incidence_cosine = sun_directions @ normal

    full_hits, full_points = finite_panel_hit_mask_prepared(
        geometry,
        reflected_directions,
        beam_radius,
    )
    full_hits &= incidence_cosine > 0
    candidates = spherical_direction_candidate_indices(
        cKDTree(sun_directions),
        geometry.center_sun_direction,
        geometry.angular_span + beam_radius,
        incidence_cosine,
    )
    indexed_hits, indexed_points = finite_panel_hit_mask_prepared(
        geometry,
        reflected_directions[candidates],
        beam_radius,
    )
    indexed_hit_indices = candidates[indexed_hits]

    np.testing.assert_array_equal(
        indexed_hit_indices,
        np.flatnonzero(full_hits),
    )
    np.testing.assert_allclose(
        indexed_points[indexed_hits],
        full_points[indexed_hit_indices],
        rtol=0,
        atol=0,
    )


def test_partitioned_candidate_index_preserves_all_exact_hits():
    rng = np.random.default_rng(31)
    sun_directions = sun_direction_enu(
        rng.uniform(0.0, 360.0, 4000),
        rng.uniform(-10.0, 85.0, 4000),
    )
    normal, width_axis, length_axis = panel_axes_enu(98.0, 15.0)
    reflected_directions = reflected_direction_enu(sun_directions, normal)
    receptor = np.array([1200.0, -2400.0, 40.0])
    width = 2.0
    length = 4890.0
    partitions = 8
    partition_length = length / partitions
    geometries = [
        prepare_panel_hit_geometry(
            receptor,
            length_axis
            * (index - (partitions - 1) / 2.0)
            * partition_length,
            normal,
            width_axis,
            length_axis,
            width,
            partition_length,
        )
        for index in range(partitions)
    ]
    parent = prepare_panel_hit_geometry(
        receptor,
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        width,
        length,
    )
    beam_radius = 0.00465
    incidence_cosine = sun_directions @ normal
    full_hits, _ = finite_panel_hit_mask_prepared(
        parent,
        reflected_directions,
        beam_radius,
    )
    full_hits &= incidence_cosine > 0

    candidates = partitioned_spherical_direction_candidate_indices(
        cKDTree(sun_directions),
        geometries,
        beam_radius,
        incidence_cosine,
    )
    exact_hits, _ = finite_panel_hit_mask_prepared(
        parent,
        reflected_directions[candidates],
        beam_radius,
    )

    np.testing.assert_array_equal(
        candidates[exact_hits],
        np.flatnonzero(full_hits),
    )


def test_solar_angular_radius_accounts_for_grazing_panel_intersections():
    normal, width_axis, length_axis = panel_axes_enu(0.0, 45.0)
    reflected = np.array([0.95, 0.22, 0.22], dtype=np.float64)
    reflected /= np.linalg.norm(reflected)
    plane_intersection = length_axis * 15.0
    receptor = plane_intersection + reflected * 100.0

    hit, hit_points = finite_panel_hit_mask(
        receptor,
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        2.0,
        2.0,
        reflected[None, :],
        0.1,
    )
    miss, _ = finite_panel_hit_mask(
        receptor,
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        2.0,
        2.0,
        reflected[None, :],
        0.02,
    )

    assert hit.tolist() == [True]
    assert miss.tolist() == [False]
    np.testing.assert_allclose(hit_points[0], length_axis, atol=1e-12)


def test_sub_panel_union_matches_full_panel_angular_footprint():
    receptor = np.array([14.0, -37.0, 1000.0])
    normal = np.array([0.0, 0.0, 1.0])
    width_axis = np.array([1.0, 0.0, 0.0])
    length_axis = np.array([0.0, 1.0, 0.0])
    width = 20.0
    length = 400.0
    groups = 19
    group_length = length / groups
    x_values = np.linspace(-26.0, 26.0, 31)
    y_values = np.linspace(-206.0, 206.0, 151)
    x_grid, y_grid = np.meshgrid(x_values, y_values)
    targets = np.column_stack((x_grid.ravel(), y_grid.ravel(), np.zeros(x_grid.size)))
    directions = receptor - targets
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)

    parent_hits, _ = finite_panel_hit_mask(
        receptor,
        np.zeros(3),
        normal,
        width_axis,
        length_axis,
        width,
        length,
        directions,
        0.00465,
    )
    grouped_hits = np.zeros_like(parent_hits)
    for index in range(groups):
        offset = (index - (groups - 1) / 2.0) * group_length
        sub_panel_hits, _ = finite_panel_hit_mask(
            receptor,
            length_axis * offset,
            normal,
            width_axis,
            length_axis,
            width,
            group_length,
            directions,
            0.00465,
        )
        grouped_hits |= sub_panel_hits

    np.testing.assert_array_equal(grouped_hits, parent_hits)


def test_mesh_occlusion_checks_ray_segment_limits():
    triangles = np.array(
        [
            [[-1.0, -1.0, 1.0], [1.0, -1.0, 1.0], [0.0, 1.0, 1.0]],
            [[-1.0, -1.0, 3.0], [1.0, -1.0, 3.0], [0.0, 1.0, 3.0]],
        ]
    )

    assert ray_mesh_occluded(np.zeros(3), np.array([0.0, 0.0, 1.0]), triangles, 2.0)
    assert not ray_mesh_occluded(
        np.zeros(3), np.array([0.0, 0.0, 1.0]), triangles, 0.5
    )


def test_batched_mesh_occlusion_matches_scalar_rays():
    rng = np.random.default_rng(23)
    triangles = rng.uniform(-10.0, 10.0, size=(24, 3, 3))
    origins = rng.uniform(-15.0, 15.0, size=(311, 3))
    directions = rng.normal(size=(311, 3))
    maximum_distances = rng.uniform(1.0, 40.0, size=311)

    expected = np.asarray(
        [
            ray_mesh_occluded(
                origin,
                direction,
                triangles,
                maximum_distance,
            )
            for origin, direction, maximum_distance in zip(
                origins,
                directions,
                maximum_distances,
            )
        ]
    )

    actual = ray_mesh_occluded_batch(
        origins,
        directions,
        triangles,
        maximum_distances,
    )

    np.testing.assert_array_equal(actual, expected)


def test_solar_vectors_accept_per_minute_angle_arrays():
    vectors = sun_direction_enu(np.array([0.0, 90.0]), np.array([0.0, 30.0]))

    np.testing.assert_allclose(vectors[0], [0, 1, 0], atol=1e-12)
    np.testing.assert_allclose(
        vectors[1],
        [np.cos(np.deg2rad(30)), 0, 0.5],
        atol=1e-12,
    )
