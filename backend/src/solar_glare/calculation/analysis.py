import gzip
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Callable

import numpy as np
from scipy.spatial import cKDTree

from solar_glare.calculation.atmosphere import (
    spectral_beer_lambert_transmittance,
)
from solar_glare.calculation.geometry import (
    enu_from_latlon,
    finite_panel_hit_mask_prepared,
    panel_axes_enu,
    partitioned_spherical_direction_candidate_indices,
    prepare_panel_hit_geometry,
    ray_mesh_occluded_batch,
)
from solar_glare.calculation.iec62471 import (
    RISK_GROUPS,
    evaluate_glare as evaluate_iec_glare,
    evaluate_glare_batch as evaluate_iec_glare_batch,
    solar_weighted_reflectivity_array,
    spectral_plot_data,
)
from solar_glare.calculation.obstacles import (
    box_obstacle_triangles,
    cylinder_obstacle_triangles,
    load_obstacle_triangles,
)
from solar_glare.calculation.profiling import AnalysisProfiler
from solar_glare.calculation.solar import (
    compute_reference_sun_paths,
    compute_solar_series,
)
from solar_glare.calculation.vectors import reflected_direction_enu, sun_direction_enu
from solar_glare.domain.studies import BoxObstacle, CylinderObstacle, PanelArray, StudyCreate

SOLAR_RADIUS_RAD = 9.3e-3 / 2.0
CHUNK_SIZE = 10_000
MODEL_VERSION = "glare-geometry-0.10-iec62471"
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
    if study.atmospheric_attenuation == "spectral_beer_lambert":
        return spectral_beer_lambert_transmittance(
            distance_m,
            study.visibility_km,
        )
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
    timestamp: datetime | str,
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
        "timestamp": timestamp.isoformat() if isinstance(timestamp, datetime) else timestamp,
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
    profiler = AnalysisProfiler()
    with profiler.stage("solar_series"):
        solar = compute_solar_series(study.site, study.interval).data
    with profiler.stage("reference_sun_paths"):
        sun_path_reference_days = compute_reference_sun_paths(
            study.site,
            [int(year) for year in solar.index.year.unique()],
        )
    with profiler.stage("geometry_setup"):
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
        obstacle_meshes = []
        for obstacle in study.obstacles:
            if isinstance(obstacle, BoxObstacle):
                triangles = box_obstacle_triangles(obstacle, study.site)
            elif isinstance(obstacle, CylinderObstacle):
                triangles = cylinder_obstacle_triangles(obstacle, study.site)
            else:
                triangles = load_obstacle_triangles(
                    obstacle, study.site, asset_paths[obstacle.asset_id]
                )
            obstacle_meshes.append(triangles)
            profiler.increment("obstacle_triangles", len(triangles))

    total_pairs = len(study.cases) * len(study.receptors)
    pair_progress = 0
    pair_summaries = []
    event_count = 0
    hourly_event_counts = [0] * 24
    daily_event_counts: dict[str, int] = {}
    calendar_heatmap_counts: dict[tuple[str, int], int] = {}
    calendar_heatmap_risks: dict[tuple[str, int], dict[str, int]] = {}
    sun_position_counts = np.zeros((18, 24), dtype=np.int64)
    glare_incidence_by_array = {
        array.id: {
            "minimum_deg": None,
            "maximum_deg": None,
            "event_count": 0,
            "risk_counts": dict.fromkeys(RISK_GROUPS, 0),
            "bin_counts": [[0] * len(RISK_GROUPS) for _ in range(90)],
        }
        for array in study.arrays
    }
    sun_sample_step = max(1, math.ceil(len(solar) / 8760))
    sun_path_points = []
    analysis_dates = [
        timestamp.strftime("%Y-%m-%d")
        for timestamp in solar.index.normalize().unique()
    ]
    with profiler.stage("display_sun_path"):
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
    profiler.increment("solar_samples", len(solar))
    profiler.increment("case_count", len(study.cases))
    profiler.increment("receptor_count", len(study.receptors))
    profiler.increment("obstacle_count", len(study.obstacles))
    profiler.increment("pair_count", total_pairs)
    with profiler.stage("daylight_filter"):
        active_sample_indices = np.flatnonzero(
            (solar["apparent_elevation"].to_numpy() > 0)
            & (solar["dni"].to_numpy() > study.minimum_dni_w_m2)
        )
        active_solar = solar.iloc[active_sample_indices]
        active_sun_vectors = sun_direction_enu(
            active_solar["azimuth"].to_numpy(),
            active_solar["apparent_elevation"].to_numpy(),
        )
    profiler.increment("active_solar_samples", len(active_solar))
    profiler.increment(
        "skipped_inactive_solar_samples", len(solar) - len(active_solar)
    )
    with profiler.stage("solar_direction_index"):
        solar_direction_index = (
            cKDTree(active_sun_vectors)
            if len(active_sun_vectors)
            else None
        )
    active_timestamps = tuple(
        timestamp.to_pydatetime().isoformat() for timestamp in active_solar.index
    )
    active_dni = active_solar["dni"].to_numpy()
    active_azimuth = active_solar["azimuth"].to_numpy()
    active_elevation = active_solar["apparent_elevation"].to_numpy()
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
                with profiler.stage("case_reflection_setup"):
                    case_reflected = reflected_direction_enu(
                        active_sun_vectors,
                        normal,
                    )
                    case_incidence_cosine = active_sun_vectors @ normal
                    case_incidence_deg = np.degrees(
                        np.arccos(np.clip(case_incidence_cosine, -1.0, 1.0))
                    )
                    case_iec_reflectivity = solar_weighted_reflectivity_array(
                        case_incidence_deg,
                        array,
                    )
                for receptor in study.receptors:
                    pair_started_at = perf_counter()
                    receptor_position = receptor_positions[receptor.id]
                    distance_m = float(np.linalg.norm(receptor_position - panel_center))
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
                    with profiler.stage("receptor_geometry_setup"):
                        parent_geometry = prepare_panel_hit_geometry(
                            receptor_position,
                            panel_center,
                            normal,
                            width_axis,
                            length_axis,
                            array.width_m,
                            array.length_m,
                        )
                        candidate_partition_count = min(8, sub_panel_count)
                        candidate_partition_length = (
                            array.length_m / candidate_partition_count
                        )
                        candidate_geometries = [
                            prepare_panel_hit_geometry(
                                receptor_position,
                                panel_center
                                + length_axis
                                * (
                                    partition_index
                                    - (candidate_partition_count - 1) / 2.0
                                )
                                * candidate_partition_length,
                                normal,
                                width_axis,
                                length_axis,
                                array.width_m,
                                candidate_partition_length,
                            )
                            for partition_index in range(
                                candidate_partition_count
                            )
                        ]
                        sub_panel_geometries = []
                        for sub_panel_index in range(sub_panel_count):
                            offset = (
                                sub_panel_index - (sub_panel_count - 1) / 2.0
                            ) * sub_panel_length
                            sub_panel_center = panel_center + length_axis * offset
                            sub_panel_geometries.append(
                                (
                                    sub_panel_center,
                                    prepare_panel_hit_geometry(
                                        receptor_position,
                                        sub_panel_center,
                                        normal,
                                        width_axis,
                                        length_axis,
                                        array.width_m,
                                        sub_panel_length,
                                    ),
                                )
                            )
                        with profiler.stage("candidate_index_query"):
                            parent_candidate_indices = (
                                partitioned_spherical_direction_candidate_indices(
                                    solar_direction_index,
                                    candidate_geometries,
                                    beam_radius,
                                    case_incidence_cosine,
                                )
                            )
                        profiler.increment(
                            "indexed_parent_candidate_samples",
                            len(parent_candidate_indices),
                        )

                    pending_iec_candidates = []
                    candidate_chunks = np.unique(
                        parent_candidate_indices // CHUNK_SIZE
                    )
                    for candidate_chunk in candidate_chunks:
                        start = int(candidate_chunk * CHUNK_SIZE)
                        chunk_geometry_started_at = perf_counter()
                        profiler.increment("chunks")
                        stop = min(start + CHUNK_SIZE, len(active_solar))
                        timestamps = active_solar.index[start:stop]
                        timestamp_values = active_timestamps[start:stop]
                        dni_values = active_dni[start:stop]
                        azimuth_values = active_azimuth[start:stop]
                        elevation_values = active_elevation[start:stop]
                        sun_vectors = active_sun_vectors[start:stop]
                        reflected = case_reflected[start:stop]
                        incidence_cosine = case_incidence_cosine[start:stop]
                        incidence_deg_values = case_incidence_deg[start:stop]
                        iec_reflectivity_values = case_iec_reflectivity[start:stop]
                        candidate_start = int(
                            np.searchsorted(parent_candidate_indices, start, side="left")
                        )
                        candidate_stop = int(
                            np.searchsorted(parent_candidate_indices, stop, side="left")
                        )
                        candidate_indices = (
                            parent_candidate_indices[candidate_start:candidate_stop] - start
                        )
                        parent_hits = np.zeros(stop - start, dtype=bool)
                        parent_hit_points = np.empty((stop - start, 3), dtype=np.float64)
                        if candidate_indices.size:
                            candidate_hits, candidate_hit_points = (
                                finite_panel_hit_mask_prepared(
                                    parent_geometry,
                                    reflected[candidate_indices],
                                    beam_radius,
                                )
                            )
                            parent_hits[candidate_indices] = candidate_hits
                            parent_hit_points[candidate_indices] = candidate_hit_points

                        parent_indices = np.flatnonzero(parent_hits)
                        profiler.record_duration(
                            "chunk_geometry", chunk_geometry_started_at
                        )
                        profiler.increment("parent_candidate_samples", len(parent_indices))
                        if parent_indices.size:
                            sub_panel_centers = np.asarray(
                                [
                                    geometry.center_sun_direction
                                    for _, geometry in sub_panel_geometries
                                ]
                            )
                            sub_panel_candidate_thresholds = np.asarray(
                                [
                                    math.cos(
                                        geometry.angular_span + beam_radius
                                    )
                                    for _, geometry in sub_panel_geometries
                                ]
                            )
                            sub_panel_candidate_masks = (
                                sun_vectors[parent_indices]
                                @ sub_panel_centers.T
                                >= sub_panel_candidate_thresholds
                            )
                            for sub_panel_index in range(sub_panel_count):
                                sub_panel_started_at = perf_counter()
                                sub_panel_center, sub_panel_geometry = (
                                    sub_panel_geometries[sub_panel_index]
                                )
                                if sub_panel_count == 1:
                                    hit_indices = parent_indices
                                    hit_points = parent_hit_points[hit_indices]
                                else:
                                    candidate_local_indices = np.flatnonzero(
                                        sub_panel_candidate_masks[
                                            :,
                                            sub_panel_index,
                                        ]
                                    )
                                    if candidate_local_indices.size == 0:
                                        profiler.record_duration(
                                            "sub_panel_geometry",
                                            sub_panel_started_at,
                                        )
                                        continue
                                    sub_panel_hits, sub_panel_hit_points = (
                                        finite_panel_hit_mask_prepared(
                                            sub_panel_geometry,
                                            reflected[
                                                parent_indices[
                                                    candidate_local_indices
                                                ]
                                            ],
                                            beam_radius,
                                        )
                                    )
                                    local_indices = np.flatnonzero(sub_panel_hits)
                                    hit_indices = parent_indices[
                                        candidate_local_indices[local_indices]
                                    ]
                                    hit_points = sub_panel_hit_points[local_indices]
                                profiler.record_duration(
                                    "sub_panel_geometry", sub_panel_started_at
                                )
                                profiler.increment("sub_panel_candidates", len(hit_indices))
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
                                occlusion_started_at = perf_counter()
                                candidates_before_occlusion = len(hit_indices)
                                if obstacle_meshes:
                                    outgoing = receptor_position - hit_points
                                    outgoing_distances = np.linalg.norm(
                                        outgoing,
                                        axis=1,
                                    )
                                    for mesh_triangles in obstacle_meshes:
                                        visible_indices = np.flatnonzero(visible)
                                        if not visible_indices.size:
                                            break
                                        profiler.increment(
                                            "occlusion_ray_tests",
                                            len(visible_indices),
                                        )
                                        incoming_blocked = ray_mesh_occluded_batch(
                                            hit_points[visible_indices],
                                            sun_vectors[hit_indices[visible_indices]],
                                            mesh_triangles,
                                        )
                                        remaining = visible_indices[~incoming_blocked]
                                        if remaining.size:
                                            profiler.increment(
                                                "occlusion_ray_tests",
                                                len(remaining),
                                            )
                                            outgoing_blocked = (
                                                ray_mesh_occluded_batch(
                                                    hit_points[remaining],
                                                    outgoing[remaining],
                                                    mesh_triangles,
                                                    outgoing_distances[remaining],
                                                )
                                            )
                                            visible[
                                                remaining[outgoing_blocked]
                                            ] = False
                                        visible[
                                            visible_indices[incoming_blocked]
                                        ] = False
                                profiler.record_duration("occlusion", occlusion_started_at)
                                visible_indices = np.flatnonzero(visible)
                                profiler.increment(
                                    "occluded_sub_panel_candidates",
                                    candidates_before_occlusion - len(visible_indices),
                                )
                                hit_indices = hit_indices[visible_indices]
                                hit_points = hit_points[visible_indices]
                                if hit_indices.size == 0:
                                    continue

                                abs_cos_ref = np.asarray(
                                    [
                                        abs(
                                            float(
                                                np.dot(
                                                    reflected[index],
                                                    iec_receptor_direction,
                                                )
                                            )
                                        )
                                        for index in hit_indices
                                    ],
                                    dtype=np.float64,
                                )
                                pending_iec_candidates.extend(
                                    (
                                        start + int(index),
                                        sub_panel_index,
                                        iec_distance_m,
                                        iec_transmittance,
                                        float(abs_cos),
                                    )
                                    for index, abs_cos in zip(
                                        hit_indices,
                                        abs_cos_ref,
                                    )
                                )

                        chunk_fraction = min(stop / len(active_solar), 1.0)
                        completed = pair_progress + chunk_fraction
                        progress_started_at = perf_counter()
                        progress(0.05 + 0.9 * completed / max(total_pairs, 1))
                        profiler.record_duration("progress_update", progress_started_at)

                    if pending_iec_candidates:
                        candidate_time_indices = np.asarray(
                            [
                                candidate[0]
                                for candidate in pending_iec_candidates
                            ],
                            dtype=np.int64,
                        )
                        candidate_distances = np.asarray(
                            [
                                candidate[2]
                                for candidate in pending_iec_candidates
                            ],
                            dtype=np.float64,
                        )
                        candidate_transmittances = np.asarray(
                            [
                                candidate[3]
                                for candidate in pending_iec_candidates
                            ],
                            dtype=np.float64,
                        )
                        candidate_abs_cos_ref = np.asarray(
                            [
                                candidate[4]
                                for candidate in pending_iec_candidates
                            ],
                            dtype=np.float64,
                        )
                        iec_started_at = perf_counter()
                        iec_evaluations = evaluate_iec_glare_batch(
                            dni_w_m2=active_dni[candidate_time_indices],
                            incidence_deg=case_incidence_deg[
                                candidate_time_indices
                            ],
                            transmittance=candidate_transmittances,
                            distance_m=candidate_distances,
                            width_m=array.width_m,
                            height_m=array.length_m,
                            array=array,
                            abs_cos_ref=candidate_abs_cos_ref,
                            reflectivity=case_iec_reflectivity[
                                candidate_time_indices
                            ],
                        )
                        profiler.record_duration(
                            "iec_evaluation",
                            iec_started_at,
                        )
                        profiler.increment(
                            "iec_evaluations",
                            len(iec_evaluations),
                        )

                        best_events: dict[int, tuple[dict, float, object]] = {}
                        for candidate, iec_evaluation in zip(
                            pending_iec_candidates,
                            iec_evaluations,
                        ):
                            (
                                time_index,
                                sub_panel_index,
                                _,
                                _,
                                _,
                            ) = candidate
                            event_started_at = perf_counter()
                            event = _event_for_hit(
                                timestamp=active_timestamps[time_index],
                                case_name=case.name,
                                array=array,
                                receptor_id=receptor.id,
                                azimuth_deg=active_azimuth[time_index],
                                elevation_deg=active_elevation[time_index],
                                dni_w_m2=active_dni[time_index],
                                incidence_deg=case_incidence_deg[time_index],
                                reflectivity=iec_evaluation["iec_reflectivity"],
                                transmittance=iec_evaluation[
                                    "iec_atmospheric_transmittance"
                                ],
                                distance_m=iec_evaluation["iec_distance_m"],
                            )
                            event.update(iec_evaluation)
                            event["sub_panel_index"] = sub_panel_index
                            previous = best_events.get(time_index)
                            if (
                                previous is None
                                or event["reflected_irradiance_w_m2"]
                                > previous[1]
                            ):
                                best_events[time_index] = (
                                    event,
                                    event["reflected_irradiance_w_m2"],
                                    active_solar.index[time_index],
                                )
                            profiler.record_duration(
                                "event_assembly",
                                event_started_at,
                            )

                        event_lines = []
                        event_line_chunk = None
                        for time_index in sorted(best_events):
                            event, _, timestamp = best_events[time_index]
                            current_chunk = time_index // CHUNK_SIZE
                            if (
                                event_lines
                                and current_chunk != event_line_chunk
                            ):
                                event_write_started_at = perf_counter()
                                output.write("\n".join(event_lines) + "\n")
                                profiler.record_duration(
                                    "event_artifact_write",
                                    event_write_started_at,
                                )
                                profiler.increment(
                                    "events_written",
                                    len(event_lines),
                                )
                                event_lines = []
                            event_line_chunk = current_chunk
                            event_lines.append(
                                json.dumps(event, separators=(",", ":"))
                            )
                            aggregation_started_at = perf_counter()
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
                            if calendar_key not in calendar_heatmap_risks:
                                calendar_heatmap_risks[calendar_key] = dict.fromkeys(
                                    RISK_GROUPS, 0
                                )
                            calendar_heatmap_risks[calendar_key][
                                event["iec_risk_eye"]
                            ] += 1
                            azimuth_bin = min(
                                int(event["solar_azimuth_deg"] % 360 / 15),
                                23,
                            )
                            elevation_bin = min(
                                int(event["solar_elevation_deg"] / 5),
                                17,
                            )
                            sun_position_counts[elevation_bin, azimuth_bin] += 1
                            incidence_bin = min(
                                max(int(math.floor(event["incidence_deg"])), 0),
                                89,
                            )
                            incidence_summary = glare_incidence_by_array[
                                event["array_id"]
                            ]
                            incidence_summary["event_count"] += 1
                            risk_index = RISK_GROUPS.index(event["iec_risk_eye"])
                            incidence_summary["risk_counts"][
                                event["iec_risk_eye"]
                            ] += 1
                            incidence_summary["bin_counts"][incidence_bin][
                                risk_index
                            ] += 1
                            incidence_summary["minimum_deg"] = (
                                event["incidence_deg"]
                                if incidence_summary["minimum_deg"] is None
                                else min(
                                    incidence_summary["minimum_deg"],
                                    event["incidence_deg"],
                                )
                            )
                            incidence_summary["maximum_deg"] = (
                                event["incidence_deg"]
                                if incidence_summary["maximum_deg"] is None
                                else max(
                                    incidence_summary["maximum_deg"],
                                    event["incidence_deg"],
                                )
                            )
                            irradiance = event["reflected_irradiance_w_m2"]
                            if irradiance > peak_irradiance:
                                peak_irradiance = irradiance
                                peak_timestamp = event["timestamp"]
                            profiler.record_duration(
                                "event_aggregation",
                                aggregation_started_at,
                            )
                        if event_lines:
                            event_write_started_at = perf_counter()
                            output.write("\n".join(event_lines) + "\n")
                            profiler.record_duration(
                                "event_artifact_write",
                                event_write_started_at,
                            )
                            profiler.increment("events_written", len(event_lines))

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
                    progress(0.05 + 0.9 * (pair_progress + 1) / max(total_pairs, 1))
                    profiler.record_duration("pair_processing", pair_started_at)
                    profiler.record_pair(
                        case=case.name,
                        array_id=array.id,
                        receptor_id=receptor.id,
                        duration_seconds=perf_counter() - pair_started_at,
                        event_count=pair_events,
                    )
                    pair_progress += 1

        artifact_finalize_started_at = perf_counter()
        temporary_path.replace(artifact_path)
        profiler.record_duration("artifact_finalize", artifact_finalize_started_at)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    progress(0.98)
    summary_started_at = perf_counter()
    profiler.increment("events_total", event_count)

    risk_counts_by_case = {
        case.name: dict.fromkeys(RISK_GROUPS, 0)
        for case in study.cases
    }
    for pair in pair_summaries:
        for group, count in pair["iec_risk_counts"].items():
            risk_counts_by_case[pair["case"]][group] += count
    profiler.record_duration("summary_finalization", summary_started_at)
    with profiler.stage("spectral_plot"):
        spectral_plot = spectral_plot_data()
    with profiler.stage("reflectivity_curves"):
        reflectivity_angles = np.arange(0.0, 90.0, 1.0)
        reflectivity_cache = {}
        reflectivity_curves = []
        for array in study.arrays:
            curve_key = (
                array.glass_type,
                array.glass_index,
                array.substrate_refractive_index,
                array.design_wavelength_nm,
            )
            if curve_key not in reflectivity_cache:
                reflectivity_cache[curve_key] = (
                    solar_weighted_reflectivity_array(
                        reflectivity_angles,
                        array,
                    ).tolist()
                )
            reflectivity_curves.append(
                {
                    "array_id": array.id,
                    "glass_type": array.glass_type,
                    "glass_index": array.glass_index,
                    "substrate_refractive_index": (
                        array.substrate_refractive_index
                    ),
                    "design_wavelength_nm": array.design_wavelength_nm,
                    "angles_deg": reflectivity_angles.tolist(),
                    "reflectivity": reflectivity_cache[curve_key],
                    "glare_incidence": {
                        "minimum_deg": glare_incidence_by_array[array.id][
                            "minimum_deg"
                        ],
                        "maximum_deg": glare_incidence_by_array[array.id][
                            "maximum_deg"
                        ],
                        "event_count": glare_incidence_by_array[array.id][
                            "event_count"
                        ],
                        "risk_counts": glare_incidence_by_array[array.id][
                            "risk_counts"
                        ],
                        "bins": [
                            {
                                "angle_start_deg": angle,
                                "count": sum(risk_counts),
                                "risk_counts": {
                                    risk: risk_counts[index]
                                    for index, risk in enumerate(RISK_GROUPS)
                                },
                            }
                            for angle, risk_counts in enumerate(
                                glare_incidence_by_array[array.id]["bin_counts"]
                            )
                        ],
                    },
                }
            )
    performance_profile = profiler.report()

    return {
        "model_version": MODEL_VERSION,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
        "performance_profile": performance_profile,
        "sample_count": len(solar),
        "event_count": event_count,
        "reflectivity_curves": reflectivity_curves,
        "hourly_event_counts": hourly_event_counts,
        "daily_event_counts": [
            {"date": date_label, "count": daily_event_counts.get(date_label, 0)}
            for date_label in analysis_dates
        ],
        "calendar_heatmap": [
            {"date": date_label, "half_hour": half_hour, "count": count}
            for (date_label, half_hour), count in sorted(calendar_heatmap_counts.items())
        ],
        "calendar_heatmap_iec": [
            {
                "date": date_label,
                "half_hour": half_hour,
                "risk": max(
                    RISK_GROUPS,
                    key=lambda group: (
                        _RISK_GROUP_RANK[group] if risk_counts[group] else -1
                    ),
                ),
                "risk_counts": risk_counts,
            }
            for (date_label, half_hour), risk_counts in sorted(
                calendar_heatmap_risks.items()
            )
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
                "Cauchy glass dispersion and configured ARC index/design wavelength"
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
            "spectral_plot": spectral_plot,
        },
        "reflectivity_model": (
            "solar-weighted unpolarized Fresnel glass interface over 320-2500 nm"
            if all(array.glass_type == "smooth" for array in study.arrays)
            else "solar-weighted unpolarized Fresnel with quarter-wave ARC"
        ),
        "atmospheric_attenuation": study.atmospheric_attenuation,
        "atmospheric_attenuation_model": (
            {
                "name": "spectral_beer_lambert_kruse_kim",
                "spectral_band_nm": [320.0, 2500.0],
                "visibility_km": study.visibility_km,
            }
            if study.atmospheric_attenuation == "spectral_beer_lambert"
            else {
                "name": (
                    "none"
                    if study.atmospheric_attenuation == "none"
                    else "beer_lambert_kruse_kim"
                ),
                "wavelength_nm": study.attenuation_wavelength_nm,
            }
        ),
        "limitations": [
            "IEC 62471 risk groups and allowed exposure times are screening outputs, not an independently validated or certified safety assessment.",
            "IEC 62471 applies to electrically powered incoherent broadband sources; reflected sunlight from PV is outside its stated scope, so these labels are IEC-derived screening analogies, not an IEC classification.",
            "Only retinal blue-light and retinal thermal channels are calculated; actinic UV, near-UV, ocular IR, weak-visual-stimulus retinal thermal, and skin hazards are not assessed.",
            "IEC alpha uses the parent array dimensions and winning-sub-panel-center distance, not measured 50%-emission boundaries of the reflected apparent source; IEC and ICNIRP outputs can be highly source-size sensitive.",
            "Beer-Lambert uses one configured attenuation wavelength. Spectral Beer-Lambert averages wavelength-dependent Kruse-Kim transmittance over 320-2500 nm, but wavelength-dependent reflectance, path transmission, and hazard weighting are not integrated jointly.",
            "Blue-light tmax and risk groups use IEC small-source irradiance or extended-source radiance branches with duration-dependent averaging; no finite tmax is returned as null, and the chart cap is presentation-only.",
            "The ICNIRP thermal ELV comparison reuses the IEC-derived alpha and its bounds instead of independently applying ICNIRP source-size rules.",
            "Glare-event and IEC reflectivity use the same solar-weighted Fresnel/ARC model; wavelength-dependent module reflectance measurements are not supplied.",
            "ICNIRP 2013 is shown only as a separate exposure-limit cross-check; it does not define IEC-style risk groups.",
            "Panel hits use a spherical angular expansion of the finite rectangular panel footprint.",
            "Sub-panel glare minutes are assigned to the brightest intersecting panel segment; pair totals are deduplicated by minute.",
            "Receptors are tested as points; aperture dimensions are not modeled.",
        ],
    }
