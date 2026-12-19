import math
from pathlib import Path

import numpy as np
import trimesh

from solar_glare.calculation.geometry import enu_from_latlon
from solar_glare.domain.studies import MeshObstacle, Site


def load_obstacle_triangles(
    obstacle: MeshObstacle,
    site: Site,
    asset_path: Path,
) -> np.ndarray:
    scene = trimesh.load(asset_path, force="scene", process=False)
    if not isinstance(scene, trimesh.Scene):
        raise ValueError(f"Obstacle asset {obstacle.asset_id} is not a mesh scene")
    mesh = scene.to_geometry()
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError(f"Obstacle asset {obstacle.asset_id} contains no triangles")
    if not np.isfinite(mesh.vertices).all():
        raise ValueError(f"Obstacle asset {obstacle.asset_id} has non-finite vertices")

    mesh.apply_scale(obstacle.scale_factor)
    gltf_to_enu = trimesh.transformations.rotation_matrix(math.pi / 2.0, [1, 0, 0])
    mesh.apply_transform(gltf_to_enu)
    roll = math.radians(obstacle.roll_deg)
    pitch = math.radians(obstacle.pitch_deg)
    yaw = -math.radians(obstacle.yaw_deg)
    mesh.apply_transform(trimesh.transformations.euler_matrix(roll, pitch, yaw))
    elevation = obstacle.ground_elevation_m + obstacle.base_height_agl_m
    placement = enu_from_latlon(
        site.latitude_deg,
        site.longitude_deg,
        obstacle.latitude_deg,
        obstacle.longitude_deg,
        elevation,
    )
    mesh.apply_translation(placement)
    return np.asarray(mesh.triangles, dtype=np.float64)
