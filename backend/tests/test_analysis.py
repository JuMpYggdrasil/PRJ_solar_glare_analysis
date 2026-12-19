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
from solar_glare.calculation.geometry import EARTH_RADIUS_M
from solar_glare.calculation.obstacles import load_obstacle_triangles
from solar_glare.calculation.solar import (
    compute_reference_sun_paths,
    compute_solar_series,
)
from solar_glare.calculation.vectors import reflected_direction_enu, sun_direction_enu
from solar_glare.domain.studies import MeshObstacle, PanelArray, StudyCreate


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


def test_study_summarizes_unbounded_blue_tmax(tmp_path: Path, monkeypatch):
    study, _ = _study_with_receptor_on_reflection_path()
    evaluate = analysis_module.evaluate_iec_glare

    def unbounded_blue_tmax(**kwargs):
        result = evaluate(**kwargs)
        result["iec_tmax_blue_s"] = None
        result["iec_tmax_blue_status"] = "unbounded"
        return result

    monkeypatch.setattr(analysis_module, "evaluate_iec_glare", unbounded_blue_tmax)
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
    assert 0 < _atmospheric_transmittance(attenuated_study, 1000) < 1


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
