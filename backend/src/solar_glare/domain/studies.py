from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Site(StrictModel):
    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)
    timezone: str
    altitude_m: float = Field(default=0, ge=-500, le=10000)
    temperature_c: float = Field(default=12, ge=-100, le=100)
    linke_turbidity: float | None = Field(default=None, gt=0)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {value}") from exc
        return value


class AnalysisInterval(StrictModel):
    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def require_timezone_offset(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include a timezone offset")
        if value.second != 0 or value.microsecond != 0:
            raise ValueError("Timestamps must align to a whole minute")
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "AnalysisInterval":
        if self.end <= self.start:
            raise ValueError("Interval end must be later than start")
        return self


class PanelArray(StrictModel):
    id: str
    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)
    length_m: float = Field(gt=0)
    width_m: float = Field(gt=0)
    height_agl_m: float = Field(ge=0)
    ground_elevation_m: float = 0
    azimuth_deg: float = Field(ge=0, lt=360)
    tilt_deg: float = Field(ge=0, le=90)
    glass_type: str
    glass_index: float = Field(default=1.3, gt=0)
    substrate_refractive_index: float = Field(default=1.526, gt=0)
    design_wavelength_nm: float = Field(default=600, gt=0)
    sub_panel_groups: int = Field(default=1, ge=1)
    slope_error_rad: float = Field(default=0, ge=0, le=0.1)

    @field_validator("glass_type")
    @classmethod
    def validate_glass_type(cls, value: str) -> str:
        if value not in ("smooth", "smooth_arc"):
            raise ValueError("glass_type must be 'smooth' or 'smooth_arc'")
        return value


class Receptor(StrictModel):
    id: str
    name: str
    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)
    height_agl_m: float = Field(default=1.7, ge=0)
    ground_elevation_m: float = 0
    aperture_width_m: float = Field(default=0.01, gt=0)
    aperture_height_m: float = Field(default=0.01, gt=0)


class MeshObstacle(StrictModel):
    id: str
    name: str
    asset_id: str
    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)
    base_height_agl_m: float = Field(default=0, ge=0)
    ground_elevation_m: float = 0
    scale_factor: float = Field(default=1, gt=0)
    yaw_deg: float = Field(default=0, ge=0, lt=360)
    pitch_deg: float = Field(default=0, ge=-180, le=180)
    roll_deg: float = Field(default=0, ge=-180, le=180)


class BoxObstacle(StrictModel):
    shape: Literal["box"]
    id: str
    name: str
    latitude_deg: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude_deg: float = Field(ge=-180, le=180, allow_inf_nan=False)
    base_height_agl_m: float = Field(ge=0, allow_inf_nan=False)
    ground_elevation_m: float = Field(allow_inf_nan=False)
    width_m: float = Field(gt=0, allow_inf_nan=False)
    length_m: float = Field(gt=0, allow_inf_nan=False)
    height_m: float = Field(gt=0, allow_inf_nan=False)
    yaw_deg: float = Field(ge=0, lt=360, allow_inf_nan=False)


class CylinderObstacle(StrictModel):
    shape: Literal["cylinder"]
    id: str
    name: str
    latitude_deg: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude_deg: float = Field(ge=-180, le=180, allow_inf_nan=False)
    base_height_agl_m: float = Field(ge=0, allow_inf_nan=False)
    ground_elevation_m: float = Field(allow_inf_nan=False)
    diameter_m: float = Field(gt=0, allow_inf_nan=False)
    height_m: float = Field(gt=0, allow_inf_nan=False)


class DesignCase(StrictModel):
    name: str
    array_id: str
    azimuth_deg: float = Field(ge=0, lt=360)
    tilt_deg: float = Field(ge=0, le=90)


class ContourGrid(StrictModel):
    west_longitude_deg: float = Field(ge=-180, le=180)
    south_latitude_deg: float = Field(ge=-90, le=90)
    east_longitude_deg: float = Field(ge=-180, le=180)
    north_latitude_deg: float = Field(ge=-90, le=90)
    receiver_height_agl_m: float = Field(ge=0)
    spacing_m: float = Field(gt=0)

    @model_validator(mode="after")
    def validate_bounds(self) -> "ContourGrid":
        if self.east_longitude_deg <= self.west_longitude_deg:
            raise ValueError("Contour east bound must be east of west bound")
        if self.north_latitude_deg <= self.south_latitude_deg:
            raise ValueError("Contour north bound must be north of south bound")
        return self


class StudyCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    site: Site
    interval: AnalysisInterval
    minimum_dni_w_m2: float = Field(default=20, ge=0)
    atmospheric_attenuation: Literal[
        "none", "beer_lambert", "spectral_beer_lambert"
    ] = "none"
    visibility_km: float = Field(default=20, gt=0)
    attenuation_wavelength_nm: float = Field(default=550, gt=0)
    arrays: list[PanelArray] = Field(min_length=1)
    receptors: list[Receptor] = Field(min_length=1)
    obstacles: list[MeshObstacle | BoxObstacle | CylinderObstacle] = Field(default_factory=list)
    cases: list[DesignCase] = Field(min_length=1)
    contour_grid: ContourGrid | None = None

    @model_validator(mode="after")
    def validate_references(self) -> "StudyCreate":
        array_ids = [array.id for array in self.arrays]
        if len(set(array_ids)) != len(array_ids):
            raise ValueError("Array IDs must be unique")
        receptor_ids = [receptor.id for receptor in self.receptors]
        if len(set(receptor_ids)) != len(receptor_ids):
            raise ValueError("Receptor IDs must be unique")
        obstacle_ids = [obstacle.id for obstacle in self.obstacles]
        if len(set(obstacle_ids)) != len(obstacle_ids):
            raise ValueError("Obstacle IDs must be unique")
        if any(case.array_id not in array_ids for case in self.cases):
            raise ValueError("Each design case must reference an existing array")
        if any(not case.name for case in self.cases):
            raise ValueError("Design case names cannot be empty")
        return self


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)


class ProjectRead(StrictModel):
    id: str
    name: str
    created_at: datetime


class StudyRead(StrictModel):
    id: str
    project_id: str
    configuration: StudyCreate
    created_at: datetime


JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class JobRead(StrictModel):
    id: str
    study_id: str
    status: JobStatus
    progress: float = Field(ge=0, le=1)
    error: str | None = None
    summary: dict | None = None
    created_at: datetime


class AssetRead(StrictModel):
    id: str
    file_name: str
    format: Literal["glb", "gltf"]
    size_bytes: int
    created_at: datetime


class AnalysisEventsRead(StrictModel):
    job_id: str
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=1000)
    total: int = Field(ge=0)
    events: list[dict]
