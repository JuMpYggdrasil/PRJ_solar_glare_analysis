import math
import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from solar_glare.domain.studies import AssetRead, StrictModel


class WorkspaceSettings(StrictModel):
    projectName: str = Field(min_length=1, max_length=200)
    caseName: str = Field(min_length=1, max_length=200)
    latitude: str
    longitude: str
    siteAltitudeM: str = "0"
    siteTemperatureC: str = "12"
    linkeTurbidity: str = ""
    timezone: str
    start: str
    end: str
    minimumDni: str
    attenuation: Literal["none", "beer_lambert", "spectral_beer_lambert"]
    visibility: str
    attenuationWavelength: str
    receptorHeight: str

    @field_validator("projectName", "caseName")
    @classmethod
    def require_nonempty_names(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Project and case names cannot be empty")
        return value

    @field_validator(
        "latitude",
        "longitude",
        "siteAltitudeM",
        "siteTemperatureC",
        "minimumDni",
        "visibility",
        "attenuationWavelength",
        "receptorHeight",
    )
    @classmethod
    def require_finite_number(cls, value: str) -> str:
        try:
            number = float(value)
        except ValueError as exc:
            raise ValueError("Numeric settings must contain valid numbers") from exc
        if not math.isfinite(number):
            raise ValueError("Numeric settings must be finite")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {value}") from exc
        return value

    @field_validator("start", "end")
    @classmethod
    def validate_local_datetime(cls, value: str) -> str:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", value) is None:
            raise ValueError("Study times must use YYYY-MM-DDTHH:mm local format")
        try:
            timestamp = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Study times must use ISO local date-time format") from exc
        if timestamp.tzinfo is not None or timestamp.second != 0 or timestamp.microsecond != 0:
            raise ValueError("Study times must be local and aligned to a whole minute")
        return value

    @model_validator(mode="after")
    def validate_ranges(self) -> "WorkspaceSettings":
        bounded = {
            "latitude": (-90, 90),
            "longitude": (-180, 180),
            "siteAltitudeM": (-500, 10000),
            "siteTemperatureC": (-100, 100),
        }
        for field, (minimum, maximum) in bounded.items():
            value = float(getattr(self, field))
            if value < minimum or value > maximum:
                raise ValueError(f"{field} is outside its supported range")
        if self.linkeTurbidity.strip():
            try:
                linke_turbidity = float(self.linkeTurbidity)
            except ValueError as exc:
                raise ValueError("linkeTurbidity must be a positive number or blank") from exc
            if not math.isfinite(linke_turbidity) or linke_turbidity <= 0:
                raise ValueError("linkeTurbidity must be a positive number or blank")
        nonnegative = ("minimumDni", "receptorHeight")
        if any(float(getattr(self, field)) < 0 for field in nonnegative):
            raise ValueError("Heights and minimum DNI must be non-negative")
        positive = (
            "visibility",
            "attenuationWavelength",
        )
        if any(float(getattr(self, field)) <= 0 for field in positive):
            raise ValueError("Visibility and attenuation wavelength must be positive")
        if datetime.fromisoformat(self.end) <= datetime.fromisoformat(self.start):
            raise ValueError("Study end must be later than start")
        return self


class BundleObstaclePlacement(StrictModel):
    baseHeightAglM: float = Field(ge=0, allow_inf_nan=False)
    groundElevationM: float = Field(allow_inf_nan=False)
    scaleFactor: float = Field(gt=0, allow_inf_nan=False)
    yawDeg: float = Field(ge=0, lt=360, allow_inf_nan=False)
    pitchDeg: float = Field(ge=-180, le=180, allow_inf_nan=False)
    rollDeg: float = Field(ge=-180, le=180, allow_inf_nan=False)


class BundleBoxPlacement(StrictModel):
    shape: Literal["box"]
    baseHeightAglM: float = Field(ge=0, allow_inf_nan=False)
    groundElevationM: float = Field(allow_inf_nan=False)
    widthM: float = Field(gt=0, allow_inf_nan=False)
    lengthM: float = Field(gt=0, allow_inf_nan=False)
    heightM: float = Field(gt=0, allow_inf_nan=False)
    yawDeg: float = Field(ge=0, lt=360, allow_inf_nan=False)


class BundleCylinderPlacement(StrictModel):
    shape: Literal["cylinder"]
    baseHeightAglM: float = Field(ge=0, allow_inf_nan=False)
    groundElevationM: float = Field(allow_inf_nan=False)
    diameterM: float = Field(gt=0, allow_inf_nan=False)
    heightM: float = Field(gt=0, allow_inf_nan=False)


class BundlePanelPlacement(StrictModel):
    lengthM: float = Field(gt=0, allow_inf_nan=False)
    widthM: float = Field(gt=0, allow_inf_nan=False)
    groundElevationM: float = Field(allow_inf_nan=False)
    azimuthDeg: float = Field(ge=0, lt=360, allow_inf_nan=False)
    tiltDeg: float = Field(ge=0, le=90, allow_inf_nan=False)
    glassType: Literal["smooth", "smooth_arc"]
    glassIndex: float = Field(gt=0, allow_inf_nan=False)
    substrateIndex: float = Field(gt=0, allow_inf_nan=False)
    designWavelengthNm: float = Field(gt=0, allow_inf_nan=False)
    subPanelGroups: int = Field(ge=1)
    slopeErrorRad: float = Field(ge=0, le=0.1, allow_inf_nan=False)


class WorkspaceFeature(StrictModel):
    kind: Literal["receptor", "panel", "obstacle"]
    point: tuple[float, float]
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    heightAglM: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    groundElevationM: float | None = Field(default=None, allow_inf_nan=False)
    apertureWidthM: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    apertureHeightM: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    panel: BundlePanelPlacement | None = None
    obstacle: BundleObstaclePlacement | BundleBoxPlacement | BundleCylinderPlacement | None = None

    @field_validator("name")
    @classmethod
    def require_nonempty_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Map feature names cannot be empty")
        return value

    @field_validator("point")
    @classmethod
    def validate_point(cls, value: tuple[float, float]) -> tuple[float, float]:
        latitude, longitude = value
        if not math.isfinite(latitude) or not math.isfinite(longitude):
            raise ValueError("Map coordinates must be finite")
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError("Map coordinates must be within WGS84 bounds")
        return value

    @model_validator(mode="after")
    def validate_obstacle_settings(self) -> "WorkspaceFeature":
        if self.kind == "panel":
            if self.panel is None or self.heightAglM is None:
                raise ValueError("Panel features require complete panel settings")
        if self.kind == "receptor":
            if (
                self.heightAglM is None
                or self.groundElevationM is None
                or self.apertureWidthM is None
                or self.apertureHeightM is None
            ):
                raise ValueError("Receptor features require complete receptor settings")
        if (self.kind == "obstacle") != (self.obstacle is not None):
            raise ValueError("Only obstacle features must include obstacle settings")
        if self.kind != "panel" and self.panel is not None:
            raise ValueError("Only panel features may include panel settings")
        if self.kind == "obstacle" and self.heightAglM is not None:
            raise ValueError("Obstacle features cannot include an AGL height")
        if self.kind != "receptor" and any(
            value is not None
            for value in (
                self.groundElevationM,
                self.apertureWidthM,
                self.apertureHeightM,
            )
        ):
            raise ValueError("Only receptor features may include receptor parameters")
        return self


class BundleMesh(StrictModel):
    fileName: str = Field(min_length=1, max_length=255)
    format: Literal["glb", "gltf"]

    @model_validator(mode="after")
    def validate_file_name(self) -> "BundleMesh":
        if (
            "/" in self.fileName
            or "\\" in self.fileName
            or self.fileName in (".", "..")
            or any(ord(character) < 32 or ord(character) == 127 for character in self.fileName)
        ):
            raise ValueError("Mesh file name must not contain a path")
        if not self.fileName.lower().endswith(f".{self.format}"):
            raise ValueError("Mesh file extension must match its format")
        return self


class WorkspaceConfigBundle(StrictModel):
    format: Literal["solarglare-study-config"]
    schemaVersion: Literal[2]
    settings: WorkspaceSettings
    features: list[WorkspaceFeature]
    mesh: BundleMesh | None

    @model_validator(mode="after")
    def validate_workspace(self) -> "WorkspaceConfigBundle":
        feature_ids = [feature.id for feature in self.features]
        if len(set(feature_ids)) != len(feature_ids):
            raise ValueError("Map feature IDs must be unique")
        has_mesh_obstacles = any(
            isinstance(feature.obstacle, BundleObstaclePlacement)
            for feature in self.features
        )
        if has_mesh_obstacles and self.mesh is None:
            raise ValueError("Obstacle features require an embedded mesh")
        return self


class ConfigBundleImportRead(StrictModel):
    bundle: WorkspaceConfigBundle
    asset: AssetRead | None
