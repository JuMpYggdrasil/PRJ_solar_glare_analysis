import pytest
from pydantic import ValidationError

from solar_glare.domain.config_bundle import WorkspaceConfigBundle


def valid_bundle():
    return {
        "format": "solarglare-study-config",
        "schemaVersion": 2,
        "settings": {
            "projectName": "Bundle test",
            "caseName": "Case 1",
            "latitude": "13.0",
            "longitude": "100.0",
            "timezone": "Asia/Bangkok",
            "start": "2025-03-20T06:00",
            "end": "2025-03-20T08:00",
            "minimumDni": "20",
            "attenuation": "beer_lambert",
            "visibility": "20",
            "attenuationWavelength": "550",
            "receptorHeight": "1.7",
        },
        "features": [
            {
                "kind": "panel",
                "point": [13.0, 100.0],
                "id": "panel-1",
                "name": "PV 1",
                "heightAglM": 12.5,
                "panel": {
                    "lengthM": 100,
                    "widthM": 2,
                    "groundElevationM": 0,
                    "azimuthDeg": 180,
                    "tiltDeg": 15,
                    "glassType": "smooth_arc",
                    "glassIndex": 1.3,
                    "substrateIndex": 1.526,
                    "designWavelengthNm": 600,
                    "subPanelGroups": 5,
                    "slopeErrorRad": 0,
                },
            },
            {
                "kind": "receptor",
                "point": [13.01, 100.01],
                "id": "receptor-1",
                "name": "Receptor 1",
                "heightAglM": 40,
                "groundElevationM": 2.5,
                "apertureWidthM": 0.02,
                "apertureHeightM": 0.03,
            },
        ],
        "mesh": None,
    }


def test_workspace_config_bundle_round_trips_supported_settings():
    parsed = WorkspaceConfigBundle.model_validate(valid_bundle())

    assert parsed.settings.caseName == "Case 1"
    assert parsed.settings.linkeTurbidity == ""
    assert parsed.features[0].point == (13.0, 100.0)
    assert parsed.features[0].panel.subPanelGroups == 5
    assert parsed.features[1].heightAglM == 40
    assert parsed.features[1].groundElevationM == 2.5
    assert parsed.features[1].apertureWidthM == 0.02
    assert parsed.mesh is None


def test_workspace_config_bundle_accepts_panel_agl_height():
    bundle = valid_bundle()
    bundle["features"][0]["heightAglM"] = 10

    parsed = WorkspaceConfigBundle.model_validate(bundle)

    assert parsed.features[0].heightAglM == 10


def test_workspace_config_bundle_accepts_spectral_beer_lambert():
    bundle = valid_bundle()
    bundle["settings"]["attenuation"] = "spectral_beer_lambert"

    parsed = WorkspaceConfigBundle.model_validate(bundle)

    assert parsed.settings.attenuation == "spectral_beer_lambert"


def test_workspace_config_bundle_rejects_previous_schema_version():
    bundle = valid_bundle()
    bundle["schemaVersion"] = 1

    with pytest.raises(ValidationError):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_requires_complete_feature_settings():
    bundle = valid_bundle()
    del bundle["features"][0]["panel"]

    with pytest.raises(ValidationError, match="complete panel settings"):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_rejects_panel_settings_on_receptors():
    bundle = valid_bundle()
    bundle["features"][1]["panel"] = bundle["features"][0]["panel"]

    with pytest.raises(ValidationError, match="Only panel features"):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_rejects_agl_height_on_obstacles():
    bundle = valid_bundle()
    bundle["mesh"] = {"fileName": "obstacle.glb", "format": "glb"}
    bundle["features"].append({
        "kind": "obstacle",
        "point": [13.02, 100.02],
        "id": "obstacle-1",
        "name": "Obstacle 1",
        "heightAglM": 10,
        "obstacle": {
            "baseHeightAglM": 0,
            "groundElevationM": 0,
            "scaleFactor": 1,
            "yawDeg": 0,
            "pitchDeg": 0,
            "rollDeg": 0,
        },
    })

    with pytest.raises(ValidationError, match="Obstacle features cannot include"):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_rejects_nonpositive_receptor_aperture():
    bundle = valid_bundle()
    bundle["features"][1]["apertureWidthM"] = 0

    with pytest.raises(ValidationError):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_accepts_and_validates_optional_linke_turbidity():
    bundle = valid_bundle()
    bundle["settings"]["linkeTurbidity"] = "3.5"

    parsed = WorkspaceConfigBundle.model_validate(bundle)
    assert parsed.settings.linkeTurbidity == "3.5"

    bundle["settings"]["linkeTurbidity"] = "0"
    with pytest.raises(ValidationError, match="linkeTurbidity must be a positive number"):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_requires_a_mesh_for_obstacles():
    bundle = valid_bundle()
    bundle["features"].append({
        "kind": "obstacle",
        "point": [13.02, 100.02],
        "id": "obstacle-1",
        "name": "Obstacle 1",
        "obstacle": {
            "baseHeightAglM": 0,
            "groundElevationM": 0,
            "scaleFactor": 1,
            "yawDeg": 0,
            "pitchDeg": 0,
            "rollDeg": 0,
        },
    })

    with pytest.raises(ValidationError, match="embedded mesh"):
        WorkspaceConfigBundle.model_validate(bundle)


def test_box_bundle_requires_complete_positive_dimensions_without_mesh():
    bundle = valid_bundle()
    bundle["features"].append({
        "kind": "obstacle", "point": [13.02, 100.02],
        "id": "box-1", "name": "Box",
        "obstacle": {
            "shape": "box", "baseHeightAglM": 0, "groundElevationM": 0,
            "widthM": 4, "lengthM": 10, "heightM": 6, "yawDeg": 90,
        },
    })
    parsed = WorkspaceConfigBundle.model_validate(bundle)
    assert parsed.features[-1].obstacle.lengthM == 10
    assert parsed.mesh is None

    bundle["features"][-1]["obstacle"]["heightM"] = 0
    with pytest.raises(ValidationError):
        WorkspaceConfigBundle.model_validate(bundle)


def test_cylinder_bundle_requires_valid_dimensions_without_mesh():
    bundle = valid_bundle()
    bundle["features"].append({
        "kind": "obstacle", "point": [13.02, 100.02],
        "id": "cylinder-1", "name": "Cylinder",
        "obstacle": {
            "shape": "cylinder", "baseHeightAglM": 0, "groundElevationM": 0,
            "diameterM": 4, "heightM": 6,
        },
    })
    parsed = WorkspaceConfigBundle.model_validate(bundle)
    assert parsed.features[-1].obstacle.diameterM == 4
    assert parsed.mesh is None

    del bundle["features"][-1]["obstacle"]["diameterM"]
    with pytest.raises(ValidationError):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_rejects_out_of_range_obstacle_transform():
    bundle = valid_bundle()
    bundle["mesh"] = {"fileName": "obstacle.glb", "format": "glb"}
    bundle["features"].append({
        "kind": "obstacle",
        "point": [13.02, 100.02],
        "id": "obstacle-1",
        "name": "Obstacle 1",
        "obstacle": {
            "baseHeightAglM": 0,
            "groundElevationM": 0,
            "scaleFactor": 1,
            "yawDeg": 360,
            "pitchDeg": 0,
            "rollDeg": 0,
        },
    })

    with pytest.raises(ValidationError):
        WorkspaceConfigBundle.model_validate(bundle)


def test_workspace_config_bundle_requires_datetime_local_format():
    bundle = valid_bundle()
    bundle["settings"]["start"] = "2025-03-20 06:00"

    with pytest.raises(ValidationError, match="YYYY-MM-DDTHH:mm"):
        WorkspaceConfigBundle.model_validate(bundle)
