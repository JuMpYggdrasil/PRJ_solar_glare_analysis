import gzip
import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

import solar_glare.calculation.analysis as analysis_module
import trimesh

from solar_glare.calculation.analysis import (
    _atmospheric_transmittance,
    _fresnel_reflectivity,
    calculate_study,
)
from solar_glare.calculation.geometry import EARTH_RADIUS_M, ray_mesh_occluded
from solar_glare.calculation.obstacles import (
    box_obstacle_triangles,
    cylinder_obstacle_triangles,
    load_obstacle_triangles,
)
from solar_glare.calculation.solar import (
    compute_reference_sun_paths,
    compute_solar_series,
)
from solar_glare.calculation.vectors import reflected_direction_enu, sun_direction_enu
from solar_glare.domain.studies import BoxObstacle, CylinderObstacle, MeshObstacle, PanelArray, StudyCreate


def _panel(glass_type):
    return PanelArray.model_validate({
        "id": "panel-1",
        "latitude_deg": 0,
        "longitude_deg": 0,
        "length_m": 2,
        "width_m": 1,
        "height_agl_m": 0,
        "azimuth_deg": 0,
        "tilt_deg": 0,
        "glass_type": glass_type,
        "glass_index": 1.3,
        "substrate_refractive_index": 1.526,
        "design_wavelength_nm": 600,
    })


def _study_with_receptor_on_reflection_path(hit_point_width_offset_m=0.0):
    payload = {
        "name": "one-minute deterministic test",
        "site": {"latitude_deg": 0, "longitude_deg": 0, "timezone": "Etc/UTC"},
        "interval": {
            "start": "2025-03-20T12:00:00+00:00",
            "end": "2025-03-20T12:01:00+00:00",
        },
        "minimum_dni_w_m2": 20,
        "arrays": [{
            "id": "panel-1",
            "latitude_deg": 0,
            "longitude_deg": 0,
            "length_m": 100,
            "width_m": 100,
            "height_agl_m": 0,
            "azimuth_deg": 0,
            "tilt_deg": 0,
            "glass_type": "smooth",
            "glass_index": 1.3,
        }],
        "receptors": [],
        "obstacles": [],
        "cases": [{
            "name": "case-1",
            "array_id": "panel-1",
            "azimuth_deg": 0,
            "tilt_deg": 0,
        }],
    }
    initial = StudyCreate.model_validate({**payload, "receptors": [{
        "id": "receptor-1",
        "name": "temporary",
        "latitude_deg": 0,
        "longitude_deg": 0,
        "height_agl_m": 0,
    }]})
    solar = compute_solar_series(initial.site, initial.interval).data
    sun = sun_direction_enu(
        float(solar["azimuth"].iloc[0]),
        float(solar["apparent_elevation"].iloc[0]),
    )
    reflected = reflected_direction_enu(sun, np.array([0.0, 0.0, 1.0]))
    receptor_elevation = 100.0
    ray_distance = receptor_elevation / reflected[2]
    target = (
        np.array([hit_point_width_offset_m, 0.0, 0.0])
        + reflected * ray_distance
    )
    payload["receptors"] = [{
        "id": "receptor-1",
        "name": "on-reflection-path",
        "latitude_deg": math.degrees(target[1] / EARTH_RADIUS_M),
        "longitude_deg": math.degrees(target[0] / EARTH_RADIUS_M),
        "height_agl_m": 0,
        "ground_elevation_m": receptor_elevation,
    }]
    return StudyCreate.model_validate(payload), target


def test_study_analysis_writes_a_reflection_event(tmp_path: Path):
    study, _ = _study_with_receptor_on_reflection_path()
    study = study.model_copy(
        update={
            "arrays": [
                study.arrays[0].model_copy(update={"sub_panel_groups": 5})
            ]
        }
    )
    artifact = tmp_path / "events.jsonl.gz"
    progress = []

    summary = calculate_study(study, artifact, {}, progress.append)

    assert summary["event_count"] == 1
    assert progress[-1] == 0.98
    assert summary["pairs"][0]["sub_panel_glare_minutes"] == [0, 0, 1, 0, 0]
    assert summary["daily_event_counts"][0]["count"] == 1
    assert sum(map(sum, summary["sun_position_counts"])) == 1
    assert summary["sun_path_points"]
    reflectivity_curve = summary["reflectivity_curves"][0]
    assert reflectivity_curve["array_id"] == "panel-1"
    assert reflectivity_curve["angles_deg"][0] == 0.0
    assert reflectivity_curve["angles_deg"][-1] == 89.0
    assert len(reflectivity_curve["reflectivity"]) == 90
    assert reflectivity_curve["reflectivity"][-1] > reflectivity_curve["reflectivity"][0]
    incidence = reflectivity_curve["glare_incidence"]
    assert incidence["event_count"] == 1
    assert incidence["minimum_deg"] == incidence["maximum_deg"]
    assert sum(bin_data["count"] for bin_data in incidence["bins"]) == 1
    assert sum(incidence["risk_counts"].values()) == 1
    assert len(incidence["bins"]) == 90
    profile = summary["performance_profile"]
    assert profile["schema_version"] == 1
    assert profile["total_duration_ms"] > 0
    assert profile["counters"]["solar_samples"] == 1
    assert profile["counters"]["active_solar_samples"] == 1
    assert profile["counters"]["skipped_inactive_solar_samples"] == 0
    assert profile["counters"]["events_total"] == 1
    assert profile["counters"]["events_written"] == 1
    assert profile["counters"]["iec_evaluations"] == 1
    assert profile["stages"]["solar_series"]["call_count"] == 1
    assert profile["stages"]["iec_evaluation"]["call_count"] == 1
    assert profile["pairs"] == [
        {
            "case": "case-1",
            "array_id": "panel-1",
            "receptor_id": "receptor-1",
            "duration_ms": profile["pairs"][0]["duration_ms"],
            "event_count": 1,
        }
    ]
    assert profile["pairs"][0]["duration_ms"] > 0
    assert [
        reference_day["date"]
        for reference_day in summary["sun_path_reference_days"]
    ] == ["2025-03-21", "2025-06-21", "2025-12-21"]
    with gzip.open(artifact, "rt", encoding="utf-8") as events:
        event = json.loads(events.readline())
    assert event["receptor_id"] == "receptor-1"
    assert event["sub_panel_index"] == 2
    assert event["dni_w_m2"] > study.minimum_dni_w_m2
    assert event["reflected_irradiance_w_m2"] > 0
    assert event["iec_reflected_irradiance_w_m2"] > 0
    assert event["iec_risk_eye"] in {"Exempt", "RG1", "RG2", "RG3"}
    assert event["iec_blue_branch"] in {
        "small_source_irradiance",
        "extended_source_radiance",
    }
    assert event["iec_tmax_blue_status"] in {"finite", "unbounded"}
    assert event["icnirp_thermal_elv_ratio"] >= 0
    assert summary["pairs"][0]["glare_minutes"] == 1
    assert sum(summary["pairs"][0]["sub_panel_glare_minutes"]) == 1
    assert sum(summary["pairs"][0]["iec_blue_branch_counts"].values()) == 1
    assert summary["pairs"][0]["iec_tmax_blue_status"] == event["iec_tmax_blue_status"]
    assert summary["pairs"][0]["iec_min_tmax_blue_s"] == event["iec_tmax_blue_s"]
    limitations = " ".join(summary["limitations"]).lower()
    assert "outside its stated scope" in limitations
    assert "50%-emission boundaries" in limitations
    assert "only retinal blue-light and retinal thermal" in limitations
    assert "small-source irradiance or extended-source radiance branches" in limitations
    assert "duration-dependent averaging" in limitations
    assert "icnirp thermal elv comparison reuses" in limitations


def test_indexed_receptor_grid_matches_full_candidate_scan(
    tmp_path: Path,
    monkeypatch,
):
    study, _ = _study_with_receptor_on_reflection_path()
    base_receptor = study.receptors[0]
    study = study.model_copy(
        update={
            "arrays": [
                study.arrays[0].model_copy(update={"sub_panel_groups": 5})
            ],
            "receptors": [
                base_receptor.model_copy(
                    update={
                        "id": f"contour-receptor-{index + 1}",
                        "name": f"contour_r1_c{index + 1}",
                    }
                )
                for index in range(4)
            ],
        }
    )
    optimized_artifact = tmp_path / "optimized.jsonl.gz"
    full_scan_artifact = tmp_path / "full-scan.jsonl.gz"

    optimized = calculate_study(
        study,
        optimized_artifact,
        {},
        lambda value: None,
    )
    original_selector = (
        analysis_module.partitioned_spherical_direction_candidate_indices
    )
    monkeypatch.setattr(
        analysis_module,
        "partitioned_spherical_direction_candidate_indices",
        lambda index, geometries, radius, incidence_cosine: np.flatnonzero(
            incidence_cosine > 0
        ),
    )
    full_scan = calculate_study(
        study,
        full_scan_artifact,
        {},
        lambda value: None,
    )
    monkeypatch.setattr(
        analysis_module,
        "partitioned_spherical_direction_candidate_indices",
        original_selector,
    )

    with gzip.open(optimized_artifact, "rt", encoding="utf-8") as optimized_events:
        with gzip.open(full_scan_artifact, "rt", encoding="utf-8") as full_scan_events:
            assert optimized_events.read() == full_scan_events.read()
    ignored = {"calculated_at", "performance_profile"}
    assert {
        key: value for key, value in optimized.items() if key not in ignored
    } == {
        key: value for key, value in full_scan.items() if key not in ignored
    }


def test_night_samples_are_skipped_before_panel_geometry(tmp_path: Path, monkeypatch):
    study, _ = _study_with_receptor_on_reflection_path()
    study = StudyCreate.model_validate(
        {
            **study.model_dump(mode="json"),
            "interval": {
                "start": "2025-03-20T00:00:00+00:00",
                "end": "2025-03-20T00:02:00+00:00",
            },
        }
    )
    geometry_calls = 0
    original = analysis_module.finite_panel_hit_mask_prepared

    def counted_geometry(*args, **kwargs):
        nonlocal geometry_calls
        geometry_calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(
        analysis_module,
        "finite_panel_hit_mask_prepared",
        counted_geometry,
    )

    summary = calculate_study(
        study,
        tmp_path / "night.jsonl.gz",
        {},
        lambda _: None,
    )

    assert summary["event_count"] == 0
    assert geometry_calls == 0
    assert summary["performance_profile"]["counters"]["solar_samples"] == 2
    assert summary["performance_profile"]["counters"]["active_solar_samples"] == 0
    assert (
        summary["performance_profile"]["counters"]["skipped_inactive_solar_samples"]
        == 2
    )


def test_precomputed_iec_inputs_preserve_artifact_and_summary(
    tmp_path: Path,
    monkeypatch,
):
    study, _ = _study_with_receptor_on_reflection_path()
    optimized_artifact = tmp_path / "optimized.jsonl.gz"
    reference_artifact = tmp_path / "reference.jsonl.gz"

    optimized = calculate_study(
        study,
        optimized_artifact,
        {},
        lambda _: None,
    )
    reference_evaluate = analysis_module.evaluate_iec_glare

    def scalar_evaluate_batch(**kwargs):
        count = len(kwargs["dni_w_m2"])
        transmittance = np.broadcast_to(
            np.asarray(kwargs["transmittance"]),
            (count,),
        )
        distance_m = np.broadcast_to(
            np.asarray(kwargs["distance_m"]),
            (count,),
        )
        results = []
        for index in range(count):
            results.append(
                reference_evaluate(
                    dni_w_m2=float(kwargs["dni_w_m2"][index]),
                    incidence_deg=float(kwargs["incidence_deg"][index]),
                    transmittance=float(transmittance[index]),
                    distance_m=float(distance_m[index]),
                    width_m=kwargs["width_m"],
                    height_m=kwargs["height_m"],
                    array=kwargs["array"],
                    abs_cos_ref=float(kwargs["abs_cos_ref"][index]),
                )
            )
        return results

    monkeypatch.setattr(
        analysis_module,
        "evaluate_iec_glare_batch",
        scalar_evaluate_batch,
    )
    reference = calculate_study(
        study,
        reference_artifact,
        {},
        lambda _: None,
    )

    with gzip.open(optimized_artifact, "rt", encoding="utf-8") as stream:
        optimized_events = list(stream)
    with gzip.open(reference_artifact, "rt", encoding="utf-8") as stream:
        reference_events = list(stream)
    assert optimized_events == reference_events
    normalized_optimized = {
        key: value
        for key, value in optimized.items()
        if key not in {"calculated_at", "performance_profile"}
    }
    normalized_reference = {
        key: value
        for key, value in reference.items()
        if key not in {"calculated_at", "performance_profile"}
    }
    assert normalized_optimized == normalized_reference


def test_reference_sun_paths_use_five_minute_site_local_samples():
    study, _ = _study_with_receptor_on_reflection_path()
    paths = compute_reference_sun_paths(study.site, [2025])

    assert [path["date"] for path in paths] == [
        "2025-03-21",
        "2025-06-21",
        "2025-12-21",
    ]
    for path in paths:
        points = path["points"]
        assert points
        timestamps = [datetime.fromisoformat(point["timestamp"]) for point in points]
        assert all(timestamp.strftime("%Y-%m-%d") == path["date"] for timestamp in timestamps)
        assert all(
            (later - earlier).total_seconds() == 300
            for earlier, later in zip(timestamps, timestamps[1:])
        )


def test_glare_and_iec_use_winning_subpanel_center_distance(tmp_path: Path):
    study, receptor_position = _study_with_receptor_on_reflection_path(
        hit_point_width_offset_m=20.0
    )
    study = study.model_copy(
        update={
            "atmospheric_attenuation": "beer_lambert",
            "arrays": [
                study.arrays[0].model_copy(update={"sub_panel_groups": 5})
            ],
        }
    )
    artifact = tmp_path / "distance-semantics.jsonl.gz"

    summary = calculate_study(study, artifact, {}, lambda _: None)

    with gzip.open(artifact, "rt", encoding="utf-8") as events:
        event = json.loads(events.readline())

    assert event["sub_panel_index"] == 2
    assert event["distance_m"] == pytest.approx(
        summary["pairs"][0]["panel_center_distance_m"]
    )
    assert event["iec_distance_m"] == pytest.approx(
        summary["pairs"][0]["panel_center_distance_m"]
    )
    assert event["distance_m"] == pytest.approx(event["iec_distance_m"])
    assert event["atmospheric_transmittance"] == pytest.approx(
        _atmospheric_transmittance(study, event["distance_m"])
    )
    assert event["reflectivity"] == pytest.approx(event["iec_reflectivity"])
    assert event["reflected_irradiance_w_m2"] == pytest.approx(
        event["iec_reflected_irradiance_w_m2"]
    )
    heatmap_cell = summary["calendar_heatmap_iec"][0]
    assert heatmap_cell["risk"] in ("Exempt", "RG1", "RG2", "RG3")
    assert sum(heatmap_cell["risk_counts"].values()) >= 1


def test_study_summarizes_unbounded_blue_tmax(tmp_path: Path, monkeypatch):
    study, _ = _study_with_receptor_on_reflection_path()
    evaluate_batch = analysis_module.evaluate_iec_glare_batch

    def unbounded_blue_tmax(**kwargs):
        results = evaluate_batch(**kwargs)
        for result in results:
            result["iec_tmax_blue_s"] = None
            result["iec_tmax_blue_status"] = "unbounded"
        return results

    monkeypatch.setattr(
        analysis_module,
        "evaluate_iec_glare_batch",
        unbounded_blue_tmax,
    )
    artifact = tmp_path / "unbounded-blue-tmax.jsonl.gz"

    summary = calculate_study(study, artifact, {}, lambda _: None)

    with gzip.open(artifact, "rt", encoding="utf-8") as events:
        event = json.loads(events.readline())
    pair = summary["pairs"][0]

    assert event["iec_tmax_blue_s"] is None
    assert pair["iec_min_tmax_blue_s"] is None
    assert pair["iec_tmax_blue_status"] == "unbounded"
    assert pair["iec_blue_tmax_unbounded_event_count"] == 1
    assert event["iec_atmospheric_transmittance"] == pytest.approx(
        _atmospheric_transmittance(study, event["iec_distance_m"])
    )


def test_arc_reduces_normal_incidence_reflectivity_and_atmosphere_attenuates():
    bare = float(_fresnel_reflectivity(np.array([0.0]), _panel("smooth"))[0])
    arc = float(_fresnel_reflectivity(np.array([0.0]), _panel("smooth_arc"))[0])
    study, _ = _study_with_receptor_on_reflection_path()
    attenuated_study = study.model_copy(update={"atmospheric_attenuation": "beer_lambert"})

    assert 0 < arc < bare < 1
    assert _atmospheric_transmittance(study, 1000) == 1
    assert _atmospheric_transmittance(attenuated_study, 1000) == pytest.approx(
        math.exp(-3.91 / attenuated_study.visibility_km)
    )


def test_spectral_beer_lambert_attenuates_more_realistically_across_spectrum():
    study, _ = _study_with_receptor_on_reflection_path()
    spectral = study.model_copy(
        update={"atmospheric_attenuation": "spectral_beer_lambert"}
    )
    shorter = _atmospheric_transmittance(spectral, 1000.0)
    longer = _atmospheric_transmittance(spectral, 5000.0)
    clearer = spectral.model_copy(update={"visibility_km": 100.0})

    assert 0 < longer < shorter < 1
    assert _atmospheric_transmittance(clearer, 1000.0) > shorter


def test_obstacle_mesh_blocks_the_reflected_path(tmp_path: Path):
    study, target = _study_with_receptor_on_reflection_path()
    study = study.model_copy(
        update={
            "arrays": [
                study.arrays[0].model_copy(update={"sub_panel_groups": 5})
            ]
        }
    )
    obstacle_position = target / 2
    obstacle = MeshObstacle.model_validate({
        "id": "blocker-1",
        "name": "test blocker",
        "asset_id": "test-asset",
        "latitude_deg": math.degrees(obstacle_position[1] / EARTH_RADIUS_M),
        "longitude_deg": math.degrees(obstacle_position[0] / EARTH_RADIUS_M),
        "ground_elevation_m": obstacle_position[2],
    })
    study = study.model_copy(update={"obstacles": [obstacle]})
    asset_path = tmp_path / "blocker.glb"
    asset_path.write_bytes(trimesh.creation.box(extents=[2, 2, 2]).export(file_type="glb"))
    artifact = tmp_path / "blocked-events.jsonl.gz"

    summary = calculate_study(
        study,
        artifact,
        {"test-asset": asset_path},
        lambda _: None,
    )

    assert summary["event_count"] == 0


def test_obstacle_mesh_blocks_the_incoming_sun_path(tmp_path: Path):
    study, _ = _study_with_receptor_on_reflection_path()
    solar = compute_solar_series(study.site, study.interval).data
    sun = sun_direction_enu(
        float(solar["azimuth"].iloc[0]),
        float(solar["apparent_elevation"].iloc[0]),
    )
    obstacle_position = sun * 50
    obstacle = MeshObstacle.model_validate({
        "id": "blocker-1",
        "name": "test blocker",
        "asset_id": "test-asset",
        "latitude_deg": math.degrees(obstacle_position[1] / EARTH_RADIUS_M),
        "longitude_deg": math.degrees(obstacle_position[0] / EARTH_RADIUS_M),
        "ground_elevation_m": obstacle_position[2],
    })
    study = study.model_copy(update={"obstacles": [obstacle]})
    asset_path = tmp_path / "sun-blocker.glb"
    asset_path.write_bytes(trimesh.creation.box(extents=[2, 2, 2]).export(file_type="glb"))

    summary = calculate_study(
        study,
        tmp_path / "sun-blocked-events.jsonl.gz",
        {"test-asset": asset_path},
        lambda _: None,
    )

    assert summary["event_count"] == 0


def test_gltf_y_up_mesh_is_converted_to_enu_z_up(tmp_path: Path):
    obstacle = MeshObstacle.model_validate({
        "id": "tree-1",
        "name": "asymmetric test mesh",
        "asset_id": "test-asset",
        "latitude_deg": 0,
        "longitude_deg": 0,
    })
    asset_path = tmp_path / "asymmetric.glb"
    asset_path.write_bytes(trimesh.creation.box(extents=[1, 2, 3]).export(file_type="glb"))

    triangles = load_obstacle_triangles(
        obstacle,
        _study_with_receptor_on_reflection_path()[0].site,
        asset_path,
    )
    extents = np.ptp(triangles.reshape(-1, 3), axis=0)

    np.testing.assert_allclose(extents, [1, 3, 2], atol=1e-6)


@pytest.mark.parametrize("yaw, expected_extent", [(0, [4, 10, 6]), (90, [10, 4, 6])])
def test_box_obstacle_uses_base_center_and_clockwise_yaw(yaw, expected_extent):
    study, _ = _study_with_receptor_on_reflection_path()
    box = BoxObstacle.model_validate({
        "shape": "box", "id": "box", "name": "Box",
        "latitude_deg": 0, "longitude_deg": 0,
        "width_m": 4, "length_m": 10, "height_m": 6,
        "ground_elevation_m": 3, "base_height_agl_m": 2, "yaw_deg": yaw,
    })

    vertices = box_obstacle_triangles(box, study.site).reshape(-1, 3)
    np.testing.assert_allclose(np.ptp(vertices, axis=0), expected_extent, atol=1e-8)
    np.testing.assert_allclose(vertices.min(axis=0), [-expected_extent[0] / 2, -expected_extent[1] / 2, 5], atol=1e-8)
    assert vertices[:, 2].max() == pytest.approx(11)


def test_box_obstacle_yaw_rotates_length_clockwise():
    study, _ = _study_with_receptor_on_reflection_path()
    box = BoxObstacle.model_validate({
        "shape": "box", "id": "box", "name": "Box",
        "latitude_deg": 0, "longitude_deg": 0,
        "width_m": 2, "length_m": 10, "height_m": 4,
        "ground_elevation_m": 0, "base_height_agl_m": 0, "yaw_deg": 30,
    })
    vertices = box_obstacle_triangles(box, study.site).reshape(-1, 3)
    north_end = np.array([5 * math.sin(math.radians(30)), 5 * math.cos(math.radians(30))])
    assert any(np.allclose(vertex[:2], north_end + [math.cos(math.radians(30)), -math.sin(math.radians(30))]) for vertex in vertices)


@pytest.mark.parametrize("field, value", [
    ("width_m", 0), ("length_m", -1), ("height_m", float("inf")),
    ("yaw_deg", 360), ("base_height_agl_m", -1),
])
def test_box_obstacle_rejects_invalid_dimensions_or_placement(field, value):
    payload = {
        "shape": "box", "id": "box", "name": "Box",
        "latitude_deg": 0, "longitude_deg": 0,
        "width_m": 2, "length_m": 10, "height_m": 4,
        "ground_elevation_m": 0, "base_height_agl_m": 0, "yaw_deg": 0,
    }
    payload[field] = value
    with pytest.raises(ValueError):
        BoxObstacle.model_validate(payload)


@pytest.mark.parametrize("path", ["sun", "receptor"])
def test_box_blocks_incoming_and_reflected_paths(path, tmp_path: Path):
    study, target = _study_with_receptor_on_reflection_path()
    solar = compute_solar_series(study.site, study.interval).data
    sun = sun_direction_enu(
        float(solar["azimuth"].iloc[0]), float(solar["apparent_elevation"].iloc[0])
    )
    position = sun * 50 if path == "sun" else target / 2
    box = BoxObstacle.model_validate({
        "shape": "box", "id": "box", "name": "Box",
        "latitude_deg": math.degrees(position[1] / EARTH_RADIUS_M),
        "longitude_deg": math.degrees(position[0] / EARTH_RADIUS_M),
        "width_m": 2, "length_m": 2, "height_m": 2,
        "ground_elevation_m": position[2] - 1, "base_height_agl_m": 0, "yaw_deg": 0,
    })
    unblocked = calculate_study(study, tmp_path / "clear.gz", {}, lambda _: None)
    blocked = calculate_study(
        study.model_copy(update={"obstacles": [box]}),
        tmp_path / "blocked.gz", {}, lambda _: None,
    )
    assert unblocked["event_count"] == 1
    assert blocked["event_count"] == 0
    away = box.model_copy(update={"longitude_deg": box.longitude_deg + 0.01})
    missed = calculate_study(
        study.model_copy(update={"obstacles": [away]}),
        tmp_path / "missed.gz", {}, lambda _: None,
    )
    assert missed["event_count"] == 1


def test_cylinder_geometry_is_closed_and_uses_base_center():
    study, _ = _study_with_receptor_on_reflection_path()
    cylinder = CylinderObstacle.model_validate({
        "shape": "cylinder", "id": "cylinder", "name": "Cylinder",
        "latitude_deg": 0, "longitude_deg": 0,
        "diameter_m": 4, "height_m": 6,
        "ground_elevation_m": 3, "base_height_agl_m": 2,
    })
    triangles = cylinder_obstacle_triangles(cylinder, study.site)
    vertices = triangles.reshape(-1, 3)
    np.testing.assert_allclose(vertices.min(axis=0), [-2, -2, 5], atol=1e-8)
    np.testing.assert_allclose(vertices.max(axis=0), [2, 2, 11], atol=1e-8)
    assert ray_mesh_occluded(np.array([0, 0, 0]), np.array([0, 0, 1]), triangles)
    assert ray_mesh_occluded(np.array([5, 0, 8]), np.array([-1, 0, 0]), triangles)
    assert not ray_mesh_occluded(np.array([5, 0, 8]), np.array([1, 0, 0]), triangles)


@pytest.mark.parametrize("field, value", [
    ("diameter_m", 0), ("height_m", float("inf")), ("base_height_agl_m", -1),
])
def test_cylinder_rejects_invalid_dimensions_or_placement(field, value):
    payload = {
        "shape": "cylinder", "id": "cylinder", "name": "Cylinder",
        "latitude_deg": 0, "longitude_deg": 0,
        "diameter_m": 2, "height_m": 4,
        "ground_elevation_m": 0, "base_height_agl_m": 0,
    }
    payload[field] = value
    with pytest.raises(ValueError):
        CylinderObstacle.model_validate(payload)


@pytest.mark.parametrize("path", ["sun", "receptor"])
def test_cylinder_blocks_incoming_and_reflected_paths(path, tmp_path: Path):
    study, target = _study_with_receptor_on_reflection_path()
    solar = compute_solar_series(study.site, study.interval).data
    sun = sun_direction_enu(
        float(solar["azimuth"].iloc[0]), float(solar["apparent_elevation"].iloc[0])
    )
    position = sun * 50 if path == "sun" else target / 2
    cylinder = CylinderObstacle.model_validate({
        "shape": "cylinder", "id": "cylinder", "name": "Cylinder",
        "latitude_deg": math.degrees(position[1] / EARTH_RADIUS_M),
        "longitude_deg": math.degrees(position[0] / EARTH_RADIUS_M),
        "diameter_m": 2, "height_m": 2,
        "ground_elevation_m": position[2] - 1, "base_height_agl_m": 0,
    })
    unblocked = calculate_study(study, tmp_path / "clear.gz", {}, lambda _: None)
    blocked = calculate_study(
        study.model_copy(update={"obstacles": [cylinder]}),
        tmp_path / "blocked.gz", {}, lambda _: None,
    )
    assert unblocked["event_count"] == 1
    assert blocked["event_count"] == 0
    away = cylinder.model_copy(update={"longitude_deg": cylinder.longitude_deg + 0.01})
    missed = calculate_study(
        study.model_copy(update={"obstacles": [away]}),
        tmp_path / "missed.gz", {}, lambda _: None,
    )
    assert missed["event_count"] == 1
