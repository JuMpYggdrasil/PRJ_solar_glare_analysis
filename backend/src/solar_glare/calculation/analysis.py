import gzip
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np

from solar_glare.calculation.geometry import (
    enu_from_latlon,
    finite_panel_hit_mask,
    panel_axes_enu,
    ray_mesh_occluded,
)
from solar_glare.calculation.iec62471 import (
    RISK_GROUPS,
    evaluate_glare as evaluate_iec_glare,
    spectral_plot_data,
)
from solar_glare.calculation.obstacles import load_obstacle_triangles
from solar_glare.calculation.solar import (
    compute_reference_sun_paths,
    compute_solar_series,
)
from solar_glare.calculation.vectors import reflected_direction_enu, sun_direction_enu
from solar_glare.domain.studies import PanelArray, StudyCreate

SOLAR_RADIUS_RAD = 9.3e-3 / 2.0
CHUNK_SIZE = 10_000
MODEL_VERSION = "glare-geometry-0.7-iec62471"
_RISK_GROUP_RANK = {group: rank for rank, group in enumerate(RISK_GROUPS)}


def _fresnel_reflectivity(incidence_radians: np.ndarray, array: PanelArray) -> np.ndarray:
    cosine_incident = np.clip(np.cos(incidence_radians), 0.0, 1.0)
    if array.glass_type == "smooth":
        cosine_substrate = np.sqrt(
            np.maximum(1.0 - (np.sin(incidence_radians) / array.substrate_refractive_index) ** 2, 0.0)
        )
        return _unpolarized_interface(
            cosine_incident,
            cosine_substrate,
            array.substrate_refractive_index,
        )

    film_index = array.glass_index
    substrate_index = array.substrate_refractive_index
    cosine_film = np.sqrt(
        np.maximum(1.0 - (np.sin(incidence_radians) / film_index) ** 2, 0.0)
    )
    cosine_substrate = np.sqrt(
        np.maximum(1.0 - (np.sin(incidence_radians) / substrate_index) ** 2, 0.0)
    )
    phase = np.exp(1j * math.pi * cosine_film)
    results = []
    for polarization in ("s", "p"):
        admittance_air = 1.0 * cosine_incident if polarization == "s" else 1.0 / cosine_incident
        admittance_film = (
            film_index * cosine_film
            if polarization == "s"
            else film_index / np.maximum(cosine_film, 1e-12)
        )
        admittance_substrate = (
            substrate_index * cosine_substrate
            if polarization == "s"
            else substrate_index / np.maximum(cosine_substrate, 1e-12)
        )
        first = (admittance_air - admittance_film) / (admittance_air + admittance_film)
        second = (admittance_film - admittance_substrate) / (
            admittance_film + admittance_substrate
        )
        amplitude = (first + second * phase) / (1.0 + first * second * phase)
        results.append(np.square(np.abs(amplitude)))
    return np.clip((results[0] + results[1]) / 2.0, 0.0, 1.0)


def _unpolarized_interface(
    cosine_incident: np.ndarray,
    cosine_transmitted: np.ndarray,
    refractive_index: float,
) -> np.ndarray:
    rs_denominator = cosine_incident + refractive_index * cosine_transmitted
    rp_denominator = refractive_index * cosine_incident + cosine_transmitted
    rs = np.square(
        (cosine_incident - refractive_index * cosine_transmitted)
        / np.maximum(rs_denominator, 1e-12)
    )
    rp = np.square(
        (refractive_index * cosine_incident - cosine_transmitted)
        / np.maximum(rp_denominator, 1e-12)
    )
    return np.clip((rs + rp) / 2.0, 0.0, 1.0)


def _atmospheric_transmittance(study: StudyCreate, distance_m: float) -> float:
    if study.atmospheric_attenuation == "none":
        return 1.0
    visibility = study.visibility_km
    if visibility > 50:
        exponent = 1.6
    elif visibility > 6:
        exponent = 1.3
    elif visibility > 1.2:
        exponent = 0.585 * visibility ** (1 / 3)
    else:
        exponent = 0.0
    extinction = (
        3.91
        / visibility
        * (study.attenuation_wavelength_nm / 550.0) ** (-exponent)
    )
    return math.exp(-extinction * distance_m / 1000.0)


def _event_for_hit(
    *,
    timestamp: datetime,
    case_name: str,
    array: PanelArray,
    receptor_id: str,
    azimuth_deg: float,
    elevation_deg: float,
    dni_w_m2: float,
    incidence_deg: float,
    reflectivity: float,
    transmittance: float,
    distance_m: float,
) -> dict:
    return {
        "timestamp": timestamp.isoformat(),
        "case": case_name,
        "array_id": array.id,
        "receptor_id": receptor_id,
        "solar_azimuth_deg": float(azimuth_deg),
        "solar_elevation_deg": float(elevation_deg),
        "dni_w_m2": float(dni_w_m2),
        "incidence_deg": float(incidence_deg),
        "reflectivity": float(reflectivity),
        "atmospheric_transmittance": float(transmittance),
        "reflected_irradiance_w_m2": float(dni_w_m2 * reflectivity * transmittance),
        "distance_m": float(distance_m),
    }


def calculate_study(
    study: StudyCreate,
    artifact_path: Path,
    asset_paths: dict[str, Path],
    progress: Callable[[float], None],
) -> dict:
    solar = compute_solar_series(study.site, study.interval).data
    sun_path_reference_days = compute_reference_sun_paths(
        study.site,
        [int(year) for year in solar.index.year.unique()],
    )
    arrays = {array.id: array for array in study.arrays}
    array_positions = {
        array.id: enu_from_latlon(
            study.site.latitude_deg,
            study.site.longitude_deg,
            array.latitude_deg,
            array.longitude_deg,
            array.ground_elevation_m + array.height_agl_m,
        )
        for array in study.arrays
    }
    receptor_positions = {
        receptor.id: enu_from_latlon(
            study.site.latitude_deg,
            study.site.longitude_deg,
            receptor.latitude_deg,
            receptor.longitude_deg,
            receptor.ground_elevation_m + receptor.height_agl_m,
        )
        for receptor in study.receptors
    }
    obstacle_meshes = [
        load_obstacle_triangles(obstacle, study.site, asset_paths[obstacle.asset_id])
        for obstacle in study.obstacles
    ]

    total_pairs = len(study.cases) * len(study.receptors)
    pair_progress = 0
    pair_summaries = []
    event_count = 0
    hourly_event_counts = [0] * 24
    daily_event_counts: dict[str, int] = {}
    calendar_heatmap_counts: dict[tuple[str, int], int] = {}
    sun_position_counts = np.zeros((18, 24), dtype=np.int64)
    sun_sample_step = max(1, math.ceil(len(solar) / 8760))
    sun_path_points = []
    analysis_dates = [
        timestamp.strftime("%Y-%m-%d")
        for timestamp in solar.index.normalize().unique()
    ]
    for timestamp, row in solar.iloc[::sun_sample_step].iterrows():
        elevation = float(row["apparent_elevation"])
        if elevation > 0:
            sun_path_points.append(
                {
                    "timestamp": timestamp.isoformat(),
                    "day_of_year": int(timestamp.dayofyear),
                    "azimuth_deg": float(row["azimuth"]),
                    "elevation_deg": elevation,
                }
            )
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = artifact_path.with_suffix(artifact_path.suffix + ".partial")

    try:
        with gzip.open(temporary_path, "wt", encoding="utf-8", newline="\n") as output:
            for case in study.cases:
                array = arrays[case.array_id]
                panel_center = array_positions[array.id]
                normal, width_axis, length_axis = panel_axes_enu(
                    case.azimuth_deg,
                    case.tilt_deg,
                )
                beam_radius = SOLAR_RADIUS_RAD + 6.0 * array.slope_error_rad
                sub_panel_count = array.sub_panel_groups
                sub_panel_length = array.length_m / sub_panel_count
                for receptor in study.receptors:
                    receptor_position = receptor_positions[receptor.id]
                    distance_m = float(np.linalg.norm(receptor_position - panel_center))
                    receptor_direction = (
                        receptor_position - panel_center
                    ) / max(distance_m, 1e-12)
                    pair_events = 0
                    sub_panel_glare_minutes = [0] * sub_panel_count
                    peak_irradiance = 0.0
                    peak_timestamp = None
                    iec_risk_counts = dict.fromkeys(RISK_GROUPS, 0)
                    iec_blue_branch_counts = {
                        "small_source_irradiance": 0,
                        "extended_source_radiance": 0,
                    }
                    iec_min_tmax_thermal = None
                    iec_min_tmax_blue = None
                    iec_blue_tmax_finite_count = 0
                    iec_blue_tmax_unbounded_count = 0
                    iec_peak_thermal_radiance = None
                    icnirp_peak_thermal_ratio = None

                    for start in range(0, len(solar), CHUNK_SIZE):
                        stop = min(start + CHUNK_SIZE, len(solar))
                        rows = solar.iloc[start:stop]
                        sun_vectors = sun_direction_enu(
                            rows["azimuth"].to_numpy(),
                            rows["apparent_elevation"].to_numpy(),
                        )
                        reflected = reflected_direction_enu(
                            sun_vectors,
                            normal,
                        )
                        parent_hits, parent_hit_points = finite_panel_hit_mask(
                            receptor_position,
                            panel_center,
                            normal,
                            width_axis,
                            length_axis,
                            array.width_m,
                            array.length_m,
                            reflected,
                            beam_radius,
                        )
                        incidence_cosine = sun_vectors @ normal
                        parent_hits &= incidence_cosine > 0
                        parent_hits &= rows["apparent_elevation"].to_numpy() > 0
                        parent_hits &= rows["dni"].to_numpy() > study.minimum_dni_w_m2

                        parent_indices = np.flatnonzero(parent_hits)
                        if parent_indices.size:
                            timestamps = rows.index
                            best_events: dict[int, tuple[dict, float]] = {}
                            for sub_panel_index in range(sub_panel_count):
                                if sub_panel_count == 1:
                                    sub_panel_center = panel_center
                                    hit_indices = parent_indices
                                    hit_points = parent_hit_points[hit_indices]
                                else:
                                    offset = (
                                        sub_panel_index - (sub_panel_count - 1) / 2.0
                                    ) * sub_panel_length
                                    sub_panel_center = (
                                        panel_center + length_axis * offset
                                    )
                                    sub_panel_hits, sub_panel_hit_points = (
                                        finite_panel_hit_mask(
                                            receptor_position,
                                            sub_panel_center,
                                            normal,
                                            width_axis,
                                            length_axis,
                                            array.width_m,
                                            sub_panel_length,
                                            reflected[parent_indices],
                                            beam_radius,
                                        )
                                    )
                                    local_indices = np.flatnonzero(sub_panel_hits)
                                    hit_indices = parent_indices[local_indices]
                                    hit_points = sub_panel_hit_points[local_indices]
                                if hit_indices.size == 0:
                                    continue
                                iec_distance_m = float(
                                    np.linalg.norm(receptor_position - sub_panel_center)
                                )
                                iec_receptor_direction = (
                                    receptor_position - sub_panel_center
                                ) / max(iec_distance_m, 1e-12)
                                iec_transmittance = _atmospheric_transmittance(
                                    study,
                                    iec_distance_m,
                                )

                                visible = np.ones(hit_indices.size, dtype=bool)
                                if obstacle_meshes:
                                    for local_index, index in enumerate(hit_indices):
                                        source_point = hit_points[local_index]
                                        outgoing = receptor_position - source_point
                                        outgoing_distance = float(np.linalg.norm(outgoing))
                                        for mesh_triangles in obstacle_meshes:
                                            if ray_mesh_occluded(
                                                source_point,
                                                sun_vectors[index],
                                                mesh_triangles,
                                            ) or ray_mesh_occluded(
                                                source_point,
                                                outgoing,
                                                mesh_triangles,
                                                outgoing_distance,
                                            ):
                                                visible[local_index] = False
                                                break
                                visible_indices = np.flatnonzero(visible)
                                hit_indices = hit_indices[visible_indices]
                                hit_points = hit_points[visible_indices]
                                if hit_indices.size == 0:
                                    continue

                                incidence = np.arccos(
                                    np.clip(incidence_cosine[hit_indices], -1.0, 1.0)
                                )
                                for local_index, index in enumerate(hit_indices):
                                    iec_evaluation = evaluate_iec_glare(
                                        dni_w_m2=rows["dni"].iloc[index],
                                        incidence_deg=math.degrees(
                                            float(incidence[local_index])
                                        ),
                                        transmittance=iec_transmittance,
                                        distance_m=iec_distance_m,
                                        width_m=array.width_m,
                                        height_m=array.length_m,
                                        array=array,
                                        abs_cos_ref=abs(
                                            float(
                                                np.dot(
                                                    reflected[index],
                                                    iec_receptor_direction,
                                                )
                                            )
                                        ),
                                    )
                                    event = _event_for_hit(
                                        timestamp=timestamps[index].to_pydatetime(),
                                        case_name=case.name,
                                        array=array,
                                        receptor_id=receptor.id,
                                        azimuth_deg=rows["azimuth"].iloc[index],
                                        elevation_deg=rows["apparent_elevation"].iloc[index],
                                        dni_w_m2=rows["dni"].iloc[index],
                                        incidence_deg=math.degrees(float(incidence[local_index])),
                                        reflectivity=iec_evaluation["iec_reflectivity"],
                                        transmittance=iec_evaluation[
                                            "iec_atmospheric_transmittance"
                                        ],
                                        distance_m=iec_evaluation["iec_distance_m"],
                                    )
                                    event.update(iec_evaluation)
                                    event["sub_panel_index"] = sub_panel_index
                                    previous = best_events.get(int(index))
                                    if (
                                        previous is None
                                        or event["reflected_irradiance_w_m2"] > previous[1]
                                    ):
                                        best_events[int(index)] = (
                                            event,
                                            event["reflected_irradiance_w_m2"],
                                        )

                            for index in sorted(best_events):
                                event = best_events[index][0]
                                output.write(
                                    json.dumps(event, separators=(",", ":")) + "\n"
                                )
                                pair_events += 1
                                sub_panel_glare_minutes[event["sub_panel_index"]] += 1
                                iec_risk_counts[event["iec_risk_eye"]] += 1
                                iec_blue_branch_counts[event["iec_blue_branch"]] += 1
                                iec_min_tmax_thermal = (
                                    event["iec_tmax_thermal_s"]
                                    if iec_min_tmax_thermal is None
                                    else min(
                                        iec_min_tmax_thermal,
                                        event["iec_tmax_thermal_s"],
                                    )
                                )
                                if event["iec_tmax_blue_s"] is None:
                                    iec_blue_tmax_unbounded_count += 1
                                else:
                                    iec_blue_tmax_finite_count += 1
                                    iec_min_tmax_blue = (
                                        event["iec_tmax_blue_s"]
                                        if iec_min_tmax_blue is None
                                        else min(
                                            iec_min_tmax_blue,
                                            event["iec_tmax_blue_s"],
                                        )
                                    )
                                iec_peak_thermal_radiance = (
                                    event["iec_thermal_radiance_w_sr_m2"]
                                    if iec_peak_thermal_radiance is None
                                    else max(
                                        iec_peak_thermal_radiance,
                                        event["iec_thermal_radiance_w_sr_m2"],
                                    )
                                )
                                icnirp_peak_thermal_ratio = (
                                    event["icnirp_thermal_elv_ratio"]
                                    if icnirp_peak_thermal_ratio is None
                                    else max(
                                        icnirp_peak_thermal_ratio,
                                        event["icnirp_thermal_elv_ratio"],
                                    )
                                )
                                timestamp = timestamps[index]
                                hourly_event_counts[timestamp.hour] += 1
                                date_label = timestamp.strftime("%Y-%m-%d")
                                daily_event_counts[date_label] = (
                                    daily_event_counts.get(date_label, 0) + 1
                                )
                                half_hour = timestamp.hour * 2 + timestamp.minute // 30
                                calendar_key = (date_label, half_hour)
                                calendar_heatmap_counts[calendar_key] = (
                                    calendar_heatmap_counts.get(calendar_key, 0) + 1
                                )
                                azimuth_bin = min(
                                    int(event["solar_azimuth_deg"] % 360 / 15), 23
                                )
                                elevation_bin = min(
                                    int(event["solar_elevation_deg"] / 5), 17
                                )
                                sun_position_counts[elevation_bin, azimuth_bin] += 1
                                irradiance = event["reflected_irradiance_w_m2"]
                                if irradiance > peak_irradiance:
                                    peak_irradiance = irradiance
                                    peak_timestamp = event["timestamp"]

                        chunk_fraction = min(stop / len(solar), 1.0)
                        completed = pair_progress + chunk_fraction
                        progress(0.05 + 0.9 * completed / max(total_pairs, 1))

                    event_count += pair_events
                    pair_summaries.append(
                        {
                            "case": case.name,
                            "array_id": array.id,
                            "receptor_id": receptor.id,
                            "glare_minutes": pair_events,
                            "peak_reflected_irradiance_w_m2": peak_irradiance,
                            "peak_timestamp": peak_timestamp,
                            "panel_center_distance_m": distance_m,
                            "sub_panel_groups": sub_panel_count,
                            "sub_panel_length_m": sub_panel_length,
                            "sub_panel_glare_minutes": sub_panel_glare_minutes,
                            "iec_worst_risk": max(
                                RISK_GROUPS,
                                key=lambda group: (
                                    _RISK_GROUP_RANK[group]
                                    if iec_risk_counts[group]
                                    else -1
                                ),
                            ) if pair_events else None,
                            "iec_risk_counts": iec_risk_counts,
                            "iec_blue_branch_counts": iec_blue_branch_counts,
                            "iec_min_tmax_thermal_s": iec_min_tmax_thermal,
                            "iec_min_tmax_blue_s": iec_min_tmax_blue,
                            "iec_tmax_blue_status": (
                                "not_applicable" if pair_events == 0
                                else "finite" if iec_blue_tmax_finite_count > 0
                                else "unbounded"
                            ),
                            "iec_blue_tmax_unbounded_event_count": (
                                iec_blue_tmax_unbounded_count
                            ),
                            "iec_peak_thermal_radiance_w_sr_m2": iec_peak_thermal_radiance,
                            "icnirp_peak_thermal_elv_ratio": icnirp_peak_thermal_ratio,
                            "icnirp_thermal_elv_exceeded": (
                                icnirp_peak_thermal_ratio > 1.0
                                if icnirp_peak_thermal_ratio is not None
                                else False
                            ),
                        }
                    )
                    pair_progress += 1

        temporary_path.replace(artifact_path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    progress(0.98)
    risk_counts_by_case = {
        case.name: dict.fromkeys(RISK_GROUPS, 0)
        for case in study.cases
    }
    for pair in pair_summaries:
        for group, count in pair["iec_risk_counts"].items():
            risk_counts_by_case[pair["case"]][group] += count

    return {
        "model_version": MODEL_VERSION,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
        "sample_count": len(solar),
        "event_count": event_count,
        "hourly_event_counts": hourly_event_counts,
        "daily_event_counts": [
            {"date": date_label, "count": daily_event_counts.get(date_label, 0)}
            for date_label in analysis_dates
        ],
        "calendar_heatmap": [
            {"date": date_label, "half_hour": half_hour, "count": count}
            for (date_label, half_hour), count in sorted(calendar_heatmap_counts.items())
        ],
        "sun_path_points": sun_path_points,
        "sun_path_reference_days": sun_path_reference_days,
        "sun_position_counts": sun_position_counts.tolist(),
        "pairs": pair_summaries,
        "iec_assessment": {
            "edition": "BS EN 62471:2008 (IEC 62471:2006)",
            "reference_spectrum": "IEC 60904-3:2019 Table 1 Direct",
            "reflectance_model": (
                "Solar-weighted Fresnel reflectance over 320-2500 nm; "
                "legacy Cauchy glass dispersion and configured ARC index/design wavelength"
            ),
            "clear_sky_dni_model": {
                "name": "pvlib Ineichen",
                "linke_turbidity": study.site.linke_turbidity,
                "linke_turbidity_source": (
                    "configured" if study.site.linke_turbidity is not None
                    else "pvlib climatological lookup"
                ),
            },
            "icnirp_crosscheck": (
                "ICNIRP 2013 retinal-thermal weighting against the steady-state "
                "2.8e4/alpha ELV; no ICNIRP risk-group classification"
            ),
            "risk_group_counts_by_case": risk_counts_by_case,
            "spectral_plot": spectral_plot_data(),
        },
        "reflectivity_model": (
            "single-wavelength unpolarized Fresnel glass interface"
            if all(array.glass_type == "smooth" for array in study.arrays)
            else "single-wavelength unpolarized Fresnel with quarter-wave ARC at design wavelength"
        ),
        "atmospheric_attenuation": study.atmospheric_attenuation,
        "limitations": [
            "IEC 62471 risk groups and allowed exposure times are screening outputs, not an independently validated or certified safety assessment.",
            "IEC 62471 applies to electrically powered incoherent broadband sources; reflected sunlight from PV is outside its stated scope, so these labels are IEC-derived screening analogies, not an IEC classification.",
            "Only retinal blue-light and retinal thermal channels are calculated; actinic UV, near-UV, ocular IR, weak-visual-stimulus retinal thermal, and skin hazards are not assessed.",
            "IEC alpha uses the parent array dimensions and winning-sub-panel-center distance, not measured 50%-emission boundaries of the reflected apparent source; IEC and ICNIRP outputs can be highly source-size sensitive.",
            "Spectral weighting uses a reference spectrum, solar-weighted reflectance, and one configured attenuation wavelength; wavelength-dependent reflectance and path transmittance are not integrated jointly.",
            "Blue-light tmax and risk groups use IEC small-source irradiance or extended-source radiance branches with duration-dependent averaging; no finite tmax is returned as null, and the chart cap is presentation-only.",
            "The ICNIRP thermal ELV comparison reuses the IEC-derived alpha and its bounds instead of independently applying ICNIRP source-size rules.",
            "IEC outputs use solar-weighted Fresnel reflectance; glare detection, existing reflectivity, event totals, and sub-panel attribution remain unchanged.",
            "ICNIRP 2013 is shown only as a separate exposure-limit cross-check; it does not define IEC-style risk groups.",
            "Panel hits use a spherical angular expansion of the finite rectangular panel footprint.",
            "Sub-panel glare minutes are assigned to the brightest intersecting panel segment; pair totals are deduplicated by minute.",
            "Receptors are tested as points; aperture dimensions are not modeled.",
        ],
    }
