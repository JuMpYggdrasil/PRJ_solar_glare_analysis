import base64
import hashlib
import io
import json
import threading
import time
import zipfile
from pathlib import Path

import trimesh
from fastapi.testclient import TestClient

from solar_glare import api as api_module
from solar_glare.api import app
from solar_glare.domain.config_bundle import WorkspaceConfigBundle


def valid_config_bundle():
    sample = Path(__file__).resolve().parents[2] / "examples" / "sample-study" / "synthetic.bundle.json"
    return json.loads(sample.read_text(encoding="utf-8"))


def valid_study_payload():
    return {
        "name": "study",
        "site": {
            "latitude_deg": 13.0,
            "longitude_deg": 100.0,
            "timezone": "Asia/Bangkok",
        },
        "interval": {
            "start": "2025-03-20T12:00:00+07:00",
            "end": "2025-03-20T12:03:00+07:00",
        },
        "arrays": [{
            "id": "array-1",
            "latitude_deg": 13.0,
            "longitude_deg": 100.0,
            "length_m": 100,
            "width_m": 2,
            "height_agl_m": 12.5,
            "azimuth_deg": 98,
            "tilt_deg": 15,
            "glass_type": "smooth_arc",
        }],
        "receptors": [{
            "id": "rec-1",
            "name": "Receptor 1",
            "latitude_deg": 13,
            "longitude_deg": 100,
        }],
        "cases": [{
            "name": "case-1",
            "array_id": "array-1",
            "azimuth_deg": 98,
            "tilt_deg": 15,
        }],
    }


def test_health():
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_assessment_evidence_requires_an_existing_completed_job():
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/jobs/not-a-job/assessment-evidence"
        )

    assert response.status_code == 404


def test_job_can_be_cancelled_before_execution(monkeypatch):
    monkeypatch.setattr(api_module, "_enqueue_job", lambda job_id: None)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "cancel test"})
        study = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=valid_study_payload(),
        )
        job = client.post(f"/api/v1/studies/{study.json()['id']}/jobs")
        cancelled = client.post(f"/api/v1/jobs/{job.json()['id']}/cancel")
        repeated = client.post(f"/api/v1/jobs/{job.json()['id']}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["error"] == "Cancelled by user."
    assert repeated.json()["status"] == "cancelled"


def test_running_job_is_cancelled_and_partial_artifact_is_removed(monkeypatch):
    calculation_started = threading.Event()

    def cancellable_calculation(study, artifact_path, assets, progress):
        partial = artifact_path.with_suffix(artifact_path.suffix + ".partial")
        partial.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(b"partial")
        calculation_started.set()
        while True:
            progress(0.5)
            time.sleep(0.01)

    monkeypatch.setattr(api_module, "calculate_study", cancellable_calculation)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "running cancel"})
        study = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=valid_study_payload(),
        )
        job = client.post(f"/api/v1/studies/{study.json()['id']}/jobs")
        job_id = job.json()["id"]
        assert calculation_started.wait(5)

        cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert cancelled.status_code == 200
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = client.get(f"/api/v1/jobs/{job_id}")
            if not (
                api_module.DATA_DIR
                / "artifacts"
                / f"{job_id}.jsonl.gz.partial"
            ).exists():
                break
            time.sleep(0.02)

    assert current.json()["status"] == "cancelled"
    assert not (
        api_module.DATA_DIR / "artifacts" / f"{job_id}.jsonl.gz.partial"
    ).exists()


def test_cancellation_wins_before_worker_marks_job_completed(monkeypatch):
    calculation_started = threading.Event()
    calculation_finished = threading.Event()
    finish_calculation = threading.Event()

    def delayed_completion(study, artifact_path, assets, progress):
        calculation_started.set()
        assert finish_calculation.wait(5)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(b"complete")
        calculation_finished.set()
        return {"event_count": 0}

    monkeypatch.setattr(api_module, "calculate_study", delayed_completion)
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "completion race"})
        study = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=valid_study_payload(),
        )
        job = client.post(f"/api/v1/studies/{study.json()['id']}/jobs")
        job_id = job.json()["id"]
        assert calculation_started.wait(5)
        assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 200
        finish_calculation.set()

        assert calculation_finished.wait(5)
        deadline = time.monotonic() + 5
        artifact = api_module.DATA_DIR / "artifacts" / f"{job_id}.jsonl.gz"
        while time.monotonic() < deadline and artifact.exists():
            time.sleep(0.02)
        current = client.get(f"/api/v1/jobs/{job_id}")

    assert current.json()["status"] == "cancelled"
    assert not artifact.exists()


def test_result_endpoints_report_missing_completed_artifact():
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "missing artifact"})
        study = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=valid_study_payload(),
        )
        job = client.post(f"/api/v1/studies/{study.json()['id']}/jobs")
        job_id = job.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = client.get(f"/api/v1/jobs/{job_id}")
            if current.json()["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert current.json()["status"] == "completed", current.json()

        artifact = api_module.DATA_DIR / "artifacts" / f"{job_id}.jsonl.gz"
        artifact.unlink()

        assert client.get(f"/api/v1/jobs/{job_id}/results").status_code == 409
        assert client.get(f"/api/v1/jobs/{job_id}/results.csv").status_code == 409
        assert client.get(
            f"/api/v1/jobs/{job_id}/results.jsonl.gz"
        ).status_code == 409
        assert client.get(
            f"/api/v1/jobs/{job_id}/assessment-evidence"
        ).status_code == 409
        assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 409


def test_study_schema_rejects_timezone_naive_timestamps():
    payload = valid_study_payload()
    payload["interval"]["start"] = "2025-01-01T00:00:00"

    with TestClient(app) as client:
        response = client.post("/api/v1/projects", json={"name": "test"})
        project_id = response.json()["id"]
        response = client.post(f"/api/v1/projects/{project_id}/studies", json=payload)

    assert response.status_code == 422


def test_study_round_trip_runs_analysis_and_exposes_results():
    with TestClient(app) as client:
        project = client.post("/api/v1/projects", json={"name": "test project"})
        assert project.status_code == 201
        project_id = project.json()["id"]

        created = client.post(
            f"/api/v1/projects/{project_id}/studies",
            json=valid_study_payload(),
        )
        assert created.status_code == 201
        study_id = created.json()["id"]

        retrieved = client.get(f"/api/v1/studies/{study_id}")
        assert retrieved.status_code == 200
        assert retrieved.json()["configuration"]["cases"][0]["name"] == "case-1"

        job = client.post(f"/api/v1/studies/{study_id}/jobs")
        assert job.status_code == 202
        job_id = job.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = client.get(f"/api/v1/jobs/{job_id}")
            assert current.status_code == 200
            if current.json()["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        assert current.json()["status"] == "completed", current.json()
        assert current.json()["summary"]["sample_count"] == 3
        assert current.json()["summary"]["event_count"] == 0
        profile = current.json()["summary"]["performance_profile"]
        assert profile["schema_version"] == 1
        assert profile["counters"]["solar_samples"] == 3
        assert profile["counters"]["pair_count"] == 1
        assert profile["pairs"][0]["receptor_id"] == "rec-1"
        assert current.json()["summary"]["iec_assessment"]["edition"] == (
            "BS EN 62471:2008 (IEC 62471:2006)"
        )
        assert current.json()["summary"]["iec_assessment"]["spectral_plot"]["weights"][
            "k_thermal_icnirp"
        ] > 0
        results = client.get(f"/api/v1/jobs/{job_id}/results")
        assert results.status_code == 200
        assert results.json()["total"] == 0
        csv_result = client.get(f"/api/v1/jobs/{job_id}/results.csv")
        event_artifact = client.get(
            f"/api/v1/jobs/{job_id}/results.jsonl.gz"
        )
        evidence = client.get(
            f"/api/v1/jobs/{job_id}/assessment-evidence"
        )
        evidence_again = client.get(
            f"/api/v1/jobs/{job_id}/assessment-evidence"
        )

    assert csv_result.status_code == 200
    assert event_artifact.status_code == 200
    assert "timestamp,case,array_id,receptor_id" in csv_result.text
    assert "sub_panel_index" in csv_result.text.splitlines()[0]
    assert "iec_risk_eye" in csv_result.text.splitlines()[0]
    assert "iec_blue_branch" in csv_result.text.splitlines()[0]
    assert "iec_tmax_blue_status" in csv_result.text.splitlines()[0]
    assert "icnirp_thermal_elv_ratio" in csv_result.text.splitlines()[0]
    assert evidence.status_code == 200
    assert "assessment-evidence-" in evidence.headers["content-disposition"]
    dossier = evidence.json()
    assert dossier["assessment_status"] == "screening_only"
    assert dossier["certification_decision"] == "not_provided"
    assert dossier["assessment_context"]["status"] == "not_recorded"
    assert dossier["uncertainty_and_review"]["quantitative_uncertainty_budget"] == (
        "not_provided"
    )
    assert dossier["uncertainty_and_review"]["independent_model_validation"] == (
        "not_established"
    )
    assert dossier["integrity"]["signature"] is None
    assert dossier["job_summary"]["performance_profile"]["schema_version"] == 1
    assert len(dossier["integrity"]["study_configuration_sha256"]) == 64
    assert len(dossier["integrity"]["job_summary_sha256"]) == 64
    assert len(dossier["integrity"]["event_artifact_sha256"]) == 64
    assert hashlib.sha256(event_artifact.content).hexdigest() == (
        dossier["integrity"]["event_artifact_sha256"]
    )
    assert (
        dossier["integrity"]["study_configuration_sha256"]
        == evidence_again.json()["integrity"]["study_configuration_sha256"]
    )
    assert dossier["standards_context"]["aviation_operational_criteria"] == (
        "not_evaluated"
    )


def test_mesh_asset_upload_and_unknown_asset_validation():
    mesh_bytes = trimesh.creation.box().export(file_type="glb")
    with TestClient(app) as client:
        upload = client.post(
            "/api/v1/assets",
            files={"file": ("obstacle.glb", mesh_bytes, "model/gltf-binary")},
        )
        assert upload.status_code == 201, upload.text
        asset = upload.json()
        assert asset["format"] == "glb"
        assert asset["size_bytes"] == len(mesh_bytes)
        downloaded = client.get(f"/api/v1/assets/{asset['id']}/content")
        assert downloaded.status_code == 200
        assert downloaded.content == mesh_bytes

        project = client.post("/api/v1/projects", json={"name": "asset test"})
        payload = valid_study_payload()
        payload["obstacles"] = [{
            "id": "tree-1",
            "name": "Tree",
            "asset_id": asset["id"],
            "latitude_deg": 13,
            "longitude_deg": 100,
        }, {
            "shape": "box", "id": "box-1", "name": "Box",
            "latitude_deg": 13.01, "longitude_deg": 100.01,
            "width_m": 4, "length_m": 10, "height_m": 6,
            "ground_elevation_m": 0, "base_height_agl_m": 0, "yaw_deg": 90,
        }, {
            "shape": "box", "id": "box-2", "name": "Box 2",
            "latitude_deg": 13.02, "longitude_deg": 100.02,
            "width_m": 8, "length_m": 5, "height_m": 3,
            "ground_elevation_m": 1, "base_height_agl_m": 2, "yaw_deg": 45,
        }, {
            "shape": "cylinder", "id": "cylinder-1", "name": "Cylinder",
            "latitude_deg": 13.03, "longitude_deg": 100.03,
            "diameter_m": 4, "height_m": 6,
            "ground_elevation_m": 1, "base_height_agl_m": 2,
        }]
        created = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=payload,
        )
        assert created.status_code == 201, created.text
        job = client.post(f"/api/v1/studies/{created.json()['id']}/jobs")
        assert job.status_code == 202
        job_id = job.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = client.get(f"/api/v1/jobs/{job_id}")
            if current.json()["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert current.json()["status"] == "completed", current.json()
        evidence = client.get(
            f"/api/v1/jobs/{job_id}/assessment-evidence"
        )

        payload["obstacles"][0]["asset_id"] = "missing-asset"
        invalid = client.post(
            f"/api/v1/projects/{project.json()['id']}/studies",
            json=payload,
        )

    assert invalid.status_code == 422
    assert evidence.status_code == 200
    assert evidence.json()["integrity"]["obstacle_assets"] == [{
        "asset_id": asset["id"],
        "file_name": "obstacle.glb",
        "format": "glb",
        "size_bytes": len(mesh_bytes),
        "sha256": hashlib.sha256(mesh_bytes).hexdigest(),
    }]


def test_config_bundle_imports_mesh_and_preserves_feature_settings():
    mesh_bytes = trimesh.creation.box().export(file_type="glb")
    bundle = valid_config_bundle()
    bundle["mesh"] = {"fileName": "site-obstacle.glb", "format": "glb"}
    bundle["features"].append({
        "kind": "obstacle",
        "point": [12.65, 101.12],
        "id": "obstacle-1",
        "name": "Barrier",
        "obstacle": {
            "baseHeightAglM": 2.5,
            "groundElevationM": 1.25,
            "scaleFactor": 1.5,
            "yawDeg": 90,
            "pitchDeg": 5,
            "rollDeg": -2,
        },
    })
    bundle["features"].append({
        "kind": "obstacle", "point": [12.66, 101.13], "id": "box-1",
        "name": "Box", "obstacle": {
            "shape": "box", "widthM": 4, "lengthM": 10, "heightM": 6,
            "baseHeightAglM": 1, "groundElevationM": 2, "yawDeg": 90,
        },
    })
    bundle["features"].append({
        "kind": "obstacle", "point": [12.67, 101.14], "id": "cylinder-1",
        "name": "Cylinder", "obstacle": {
            "shape": "cylinder", "diameterM": 4, "heightM": 6,
            "baseHeightAglM": 1, "groundElevationM": 2,
        },
    })
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(bundle))
        archive.writestr("assets/obstacle.glb", mesh_bytes)

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/config-bundles/import",
            files={"file": ("comparison.sgap", archive_buffer.getvalue(), "application/zip")},
        )
        assert imported.status_code == 200, imported.text
        response = imported.json()
        assert response["bundle"]["settings"]["caseName"] == "az098_e903_t15"
        assert response["bundle"]["features"][2]["obstacle"]["scaleFactor"] == 1.5
        assert response["bundle"]["features"][3]["obstacle"]["shape"] == "box"
        assert response["bundle"]["features"][4]["obstacle"]["shape"] == "cylinder"
        assert response["asset"]["file_name"] == "site-obstacle.glb"
        downloaded = client.get(f"/api/v1/assets/{response['asset']['id']}/content")

    assert downloaded.status_code == 200
    assert downloaded.content == mesh_bytes


def test_primitive_bundle_import_and_study_job_without_mesh():
    bundle = valid_config_bundle()
    bundle["features"].append({
        "kind": "obstacle", "point": [12.65, 101.12], "id": "box-1",
        "name": "Box", "obstacle": {
            "shape": "box", "widthM": 4, "lengthM": 10, "heightM": 6,
            "baseHeightAglM": 1, "groundElevationM": 2, "yawDeg": 90,
        },
    })
    bundle["features"].append({
        "kind": "obstacle", "point": [12.66, 101.13], "id": "cylinder-1",
        "name": "Cylinder", "obstacle": {
            "shape": "cylinder", "diameterM": 4, "heightM": 6,
            "baseHeightAglM": 1, "groundElevationM": 2,
        },
    })
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(bundle))

    with TestClient(app) as client:
        imported = client.post(
            "/api/v1/config-bundles/import",
            files={"file": ("box.sgap", archive_buffer.getvalue(), "application/zip")},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["asset"] is None
        assert imported.json()["bundle"]["features"][-2]["obstacle"]["widthM"] == 4
        assert imported.json()["bundle"]["features"][-1]["obstacle"]["diameterM"] == 4
        project = client.post("/api/v1/projects", json={"name": "box test"}).json()
        payload = valid_study_payload()
        payload["obstacles"] = [{
            "shape": "box", "id": "box-1", "name": "Box",
            "latitude_deg": 13.01, "longitude_deg": 100.01,
            "width_m": 4, "length_m": 10, "height_m": 6,
            "ground_elevation_m": 2, "base_height_agl_m": 1, "yaw_deg": 90,
        }, {
            "shape": "cylinder", "id": "cylinder-1", "name": "Cylinder",
            "latitude_deg": 13.02, "longitude_deg": 100.02,
            "diameter_m": 4, "height_m": 6,
            "ground_elevation_m": 2, "base_height_agl_m": 1,
        }]
        created = client.post(f"/api/v1/projects/{project['id']}/studies", json=payload)
        assert created.status_code == 201, created.text
        job = client.post(f"/api/v1/studies/{created.json()['id']}/jobs")
        assert job.status_code == 202
        job_id = job.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = client.get(f"/api/v1/jobs/{job_id}").json()
            if current["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert current["status"] == "completed", current
        evidence = client.get(f"/api/v1/jobs/{job_id}/assessment-evidence")
        assert evidence.status_code == 200
        assert evidence.json()["integrity"]["obstacle_assets"] == []


def test_config_bundle_rejects_unexpected_archive_paths():
    bundle = valid_config_bundle()
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(bundle))
        archive.writestr("../unexpected.txt", "not allowed")

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/config-bundles/import",
            files={"file": ("unsafe.sgap", archive_buffer.getvalue(), "application/zip")},
        )

    assert response.status_code == 422
    assert "unsafe archive entry" in response.json()["detail"]


def test_downloadable_example_imports():
    manifest_path = (
        Path(__file__).resolve().parents[2]
        / "examples" / "sample-study" / "map-ta-phut.bundle.json"
    )
    sample_path = (
        Path(__file__).resolve().parents[2]
        / "frontend" / "public" / "examples" / "synthetic-example.sgap"
    )
    with zipfile.ZipFile(sample_path) as archive:
        assert archive.namelist() == ["manifest.json"]
        archived_manifest = json.loads(archive.read("manifest.json"))
    expected = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert archived_manifest == expected
    assert sum(
        feature["kind"] == "receptor" for feature in expected["features"]
    ) == 64
    assert sum(
        feature["kind"] == "obstacle" for feature in expected["features"]
    ) == 1
    obstacle = next(
        feature for feature in expected["features"]
        if feature["kind"] == "obstacle"
    )
    assert obstacle["obstacle"]["shape"] == "box"

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/config-bundles/import",
            files={"file": (sample_path.name, sample_path.read_bytes(), "application/zip")},
        )
    assert response.status_code == 200, response.text
    bundle = response.json()["bundle"]
    normalized = WorkspaceConfigBundle.model_validate(expected).model_dump(mode="json")
    assert bundle == normalized
    assert response.json()["asset"] is None


def test_gltf_upload_rejects_external_resources():
    document = b'{"asset":{"version":"2.0"},"buffers":[{"uri":"..\\\\private.bin","byteLength":4}]}'
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/assets",
            files={"file": ("external.gltf", document, "model/gltf+json")},
        )

    assert response.status_code == 422
    assert "self-contained" in response.json()["detail"]


def test_self_contained_gltf_upload_is_supported():
    exported = trimesh.creation.box().export(file_type="gltf")
    document = json.loads(exported["model.gltf"])
    for buffer in document["buffers"]:
        uri = buffer["uri"]
        binary = exported[uri]
        buffer["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binary).decode("ascii")
    body = json.dumps(document).encode("utf-8")

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/assets",
            files={"file": ("embedded.gltf", body, "model/gltf+json")},
        )

    assert response.status_code == 201, response.text
    assert response.json()["format"] == "gltf"
