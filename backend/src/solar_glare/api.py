import csv
import gzip
import hashlib
import io
import json
import logging
import stat
import threading
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from solar_glare.calculation.analysis import calculate_study
from solar_glare.domain.config_bundle import ConfigBundleImportRead, WorkspaceConfigBundle
from solar_glare.domain.studies import (
    AnalysisEventsRead,
    AssetRead,
    JobRead,
    MeshObstacle,
    ProjectCreate,
    ProjectRead,
    StudyCreate,
    StudyRead,
)
from solar_glare.persistence.database import DATA_DIR, SessionLocal
from solar_glare.persistence.models import AssetRecord, JobRecord, ProjectRecord, StudyRecord
from solar_glare.persistence.migrate import upgrade_database

logger = logging.getLogger(__name__)
MAX_ASSET_BYTES = 50 * 1024 * 1024
MAX_ASSET_FACES = 1_000_000
MAX_CONFIG_BUNDLE_BYTES = MAX_ASSET_BYTES + 2 * 1024 * 1024
MAX_CONFIG_MANIFEST_BYTES = 1024 * 1024
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="solar-analysis")
active_jobs: set[str] = set()
active_jobs_lock = threading.Lock()


class JobCancelledError(Exception):
    pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    upgrade_database()
    with SessionLocal() as session:
        interrupted = session.scalars(
            select(JobRecord).where(JobRecord.status.in_(("queued", "running")))
        ).all()
        job_ids = [record.id for record in interrupted]
        for record in interrupted:
            record.status = "queued"
            record.error = None
        session.commit()
    for job_id in job_ids:
        _enqueue_job(job_id)
    yield


app = FastAPI(title="SolarGlareAnalysis API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_session():
    with SessionLocal() as session:
        yield session


def _aware(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _job_read(record: JobRecord) -> JobRead:
    return JobRead(
        id=record.id,
        study_id=record.study_id,
        status=record.status,
        progress=record.progress,
        error=record.error,
        summary=record.summary,
        created_at=_aware(record.created_at),
    )


def _asset_path(record: AssetRecord) -> Path:
    return DATA_DIR / "assets" / f"{record.id}.{record.format}"


def _store_asset(
    data: bytes,
    original_name: str,
    mesh_format: str,
    session: Session,
) -> AssetRecord:
    asset_id = str(uuid4())
    asset_dir = DATA_DIR / "assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    target = asset_dir / f"{asset_id}.{mesh_format}"
    temporary = target.with_suffix(target.suffix + ".partial")
    temporary.write_bytes(data)
    temporary.replace(target)
    record = AssetRecord(
        id=asset_id,
        file_name=original_name[:255],
        format=mesh_format,
        size_bytes=len(data),
    )
    try:
        session.add(record)
        session.commit()
        session.refresh(record)
    except SQLAlchemyError:
        session.rollback()
        target.unlink(missing_ok=True)
        raise
    return record


def _validate_mesh(data: bytes, mesh_format: str) -> None:
    try:
        if mesh_format == "gltf":
            document = json.loads(data)
            for section in ("buffers", "images"):
                for resource in document.get(section, []):
                    uri = resource.get("uri")
                    if uri and not uri.startswith("data:"):
                        raise ValueError(
                            "GLTF uploads must be self-contained; external resource URIs are not supported."
                        )
        scene = trimesh.load(
            io.BytesIO(data),
            file_type=mesh_format,
            force="scene",
            process=False,
        )
        if not isinstance(scene, trimesh.Scene) or not scene.geometry:
            raise ValueError("The uploaded file contains no mesh geometry.")
        mesh = scene.to_geometry()
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            raise ValueError("The uploaded file contains no triangles.")
        if len(mesh.faces) > MAX_ASSET_FACES:
            raise ValueError(f"Mesh exceeds the {MAX_ASSET_FACES} triangle limit.")
        if not np.isfinite(mesh.vertices).all():
            raise ValueError("Mesh vertices must be finite.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not parse the {mesh_format.upper()} mesh: {exc}") from exc


def _enqueue_job(job_id: str) -> None:
    with active_jobs_lock:
        if job_id in active_jobs:
            return
        active_jobs.add(job_id)
    future = executor.submit(_run_job, job_id)
    future.add_done_callback(lambda _: _forget_job(job_id))


def _forget_job(job_id: str) -> None:
    with active_jobs_lock:
        active_jobs.discard(job_id)


def _run_job(job_id: str) -> None:
    artifact_id = f"{job_id}.jsonl.gz"
    artifact_path = DATA_DIR / "artifacts" / artifact_id
    try:
        with SessionLocal() as session:
            job = session.get(JobRecord, job_id)
            if job is None:
                logger.error("Analysis job %s disappeared before execution", job_id)
                return
            if job.status == "cancelled":
                return
            study_record = session.get(StudyRecord, job.study_id)
            if study_record is None:
                raise ValueError(f"Study {job.study_id} no longer exists.")
            study = StudyCreate.model_validate(study_record.configuration)
            assets = {
                asset.id: _asset_path(asset)
                for asset in session.scalars(select(AssetRecord)).all()
            }
            missing = sorted(
                {obstacle.asset_id for obstacle in study.obstacles if isinstance(obstacle, MeshObstacle)} - assets.keys()
            )
            if missing:
                raise ValueError(f"Obstacle assets are unavailable: {', '.join(missing)}")
            started = session.execute(
                update(JobRecord)
                .where(JobRecord.id == job_id, JobRecord.status == "queued")
                .values(
                    status="running",
                    progress=max(job.progress, 0.01),
                    error=None,
                )
            )
            session.commit()
            if started.rowcount != 1:
                return

        def update_progress(value: float) -> None:
            with SessionLocal() as session:
                record = session.get(JobRecord, job_id)
                if record is None:
                    raise RuntimeError(f"Analysis job {job_id} disappeared during execution.")
                if record.status == "cancelled":
                    raise JobCancelledError
                record.progress = min(max(value, 0.01), 0.99)
                session.commit()

        summary = calculate_study(study, artifact_path, assets, update_progress)
        with SessionLocal() as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                raise RuntimeError(f"Analysis job {job_id} disappeared after calculation.")
            finished = session.execute(
                update(JobRecord)
                .where(JobRecord.id == job_id, JobRecord.status == "running")
                .values(
                    status="completed",
                    progress=1.0,
                    summary=summary,
                    results_artifact=artifact_id,
                    error=None,
                )
            )
            session.commit()
            if finished.rowcount != 1:
                artifact_path.unlink(missing_ok=True)
    except JobCancelledError:
        partial = artifact_path.with_suffix(artifact_path.suffix + ".partial")
        partial.unlink(missing_ok=True)
        logger.info("Analysis job %s was cancelled", job_id)
    except Exception as exc:
        logger.exception("Analysis job %s failed", job_id)
        partial = artifact_path.with_suffix(artifact_path.suffix + ".partial")
        partial.unlink(missing_ok=True)
        with SessionLocal() as session:
            record = session.get(JobRecord, job_id)
            if record is not None:
                record.status = "failed"
                record.error = str(exc) or exc.__class__.__name__
                session.commit()


def _require_completed_job(job_id: str, session: Session) -> JobRecord:
    record = session.get(JobRecord, job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if record.status != "completed" or not record.results_artifact:
        detail = record.error or f"Results are not ready (job status: {record.status})."
        raise HTTPException(status_code=409, detail=detail)
    return record


def _require_event_artifact(record: JobRecord) -> Path:
    if not record.results_artifact:
        raise HTTPException(
            status_code=409,
            detail="The completed job's event artifact is unavailable.",
        )
    artifact_path = DATA_DIR / "artifacts" / record.results_artifact
    if not artifact_path.is_file():
        raise HTTPException(
            status_code=409,
            detail="The completed job's event artifact is unavailable.",
        )
    return artifact_path


def _iter_events(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            if line.strip():
                yield json.loads(line)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/projects", response_model=list[ProjectRead])
def list_projects(session: Session = Depends(get_session)):
    records = session.scalars(select(ProjectRecord).order_by(ProjectRecord.created_at.desc())).all()
    return [
        ProjectRead(id=record.id, name=record.name, created_at=_aware(record.created_at))
        for record in records
    ]


@app.post("/api/v1/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, session: Session = Depends(get_session)):
    record = ProjectRecord(name=payload.name)
    session.add(record)
    session.commit()
    session.refresh(record)
    return ProjectRead(id=record.id, name=record.name, created_at=_aware(record.created_at))


@app.post("/api/v1/assets", response_model=AssetRead, status_code=status.HTTP_201_CREATED)
async def upload_asset(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    original_name = Path(file.filename or "").name
    if any(ord(character) < 32 or ord(character) == 127 for character in original_name):
        raise HTTPException(status_code=422, detail="Mesh file name contains invalid characters.")
    suffix = Path(original_name).suffix.lower()
    if suffix not in (".glb", ".gltf"):
        raise HTTPException(status_code=415, detail="Only GLB and GLTF mesh files are supported.")
    data = await file.read(MAX_ASSET_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="The uploaded mesh is empty.")
    if len(data) > MAX_ASSET_BYTES:
        raise HTTPException(status_code=413, detail="Mesh files must be no larger than 50 MiB.")
    mesh_format = suffix[1:]
    try:
        _validate_mesh(data, mesh_format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    record = _store_asset(data, original_name, mesh_format, session)
    return AssetRead(
        id=record.id,
        file_name=record.file_name,
        format=record.format,
        size_bytes=record.size_bytes,
        created_at=_aware(record.created_at),
    )


@app.get("/api/v1/assets/{asset_id}/content")
def download_asset(asset_id: str, session: Session = Depends(get_session)):
    record = session.get(AssetRecord, asset_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    path = _asset_path(record)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset content is unavailable")
    media_type = "model/gltf-binary" if record.format == "glb" else "model/gltf+json"
    return FileResponse(path, media_type=media_type, filename=record.file_name)


@app.post(
    "/api/v1/config-bundles/import",
    response_model=ConfigBundleImportRead,
)
async def import_config_bundle(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    original_name = Path(file.filename or "").name
    if Path(original_name).suffix.lower() not in (".sgap", ".zip"):
        raise HTTPException(status_code=415, detail="Upload a .sgap ZIP configuration bundle.")
    data = await file.read(MAX_CONFIG_BUNDLE_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="The configuration bundle is empty.")
    if len(data) > MAX_CONFIG_BUNDLE_BYTES:
        raise HTTPException(status_code=413, detail="The configuration bundle is too large.")

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if len(names) != len(set(names)) or len(entries) > 2:
                raise ValueError("Bundle must contain a manifest and at most one mesh.")
            if any(
                entry.is_dir()
                or entry.flag_bits & 0x1
                or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                for entry in entries
            ):
                raise ValueError("Bundle contains an unsupported or unsafe archive entry.")
            allowed_paths = {"manifest.json", "assets/obstacle.glb", "assets/obstacle.gltf"}
            if any(name not in allowed_paths for name in names):
                raise ValueError("Bundle contains an unsafe archive entry path.")
            if "manifest.json" not in names:
                raise ValueError("Bundle is missing manifest.json.")
            manifest_info = next(entry for entry in entries if entry.filename == "manifest.json")
            if manifest_info.file_size > MAX_CONFIG_MANIFEST_BYTES:
                raise ValueError("Bundle manifest exceeds the 1 MiB limit.")
            if sum(entry.file_size for entry in entries) > MAX_ASSET_BYTES + MAX_CONFIG_MANIFEST_BYTES:
                raise ValueError("Bundle contents exceed the uncompressed size limit.")
            manifest = json.loads(archive.read("manifest.json"))
            bundle = WorkspaceConfigBundle.model_validate(manifest)
            mesh_data = None
            expected_names = {"manifest.json"}
            if bundle.mesh is not None:
                mesh_path = f"assets/obstacle.{bundle.mesh.format}"
                expected_names.add(mesh_path)
                if mesh_path not in names:
                    raise ValueError("Bundle is missing its declared obstacle mesh.")
                mesh_info = next(entry for entry in entries if entry.filename == mesh_path)
                if mesh_info.file_size > MAX_ASSET_BYTES:
                    raise ValueError("Obstacle mesh exceeds the 50 MiB limit.")
                mesh_data = archive.read(mesh_path)
                if len(mesh_data) != mesh_info.file_size:
                    raise ValueError("Obstacle mesh size does not match the archive metadata.")
                _validate_mesh(mesh_data, bundle.mesh.format)
            if set(names) != expected_names:
                raise ValueError("Bundle contains unexpected archive paths.")
    except (
        zipfile.BadZipFile,
        json.JSONDecodeError,
        ValidationError,
        KeyError,
        RuntimeError,
        NotImplementedError,
        OSError,
        EOFError,
        zlib.error,
        ValueError,
    ) as exc:
        raise HTTPException(status_code=422, detail=f"Invalid configuration bundle: {exc}") from exc

    asset_read = None
    if mesh_data is not None and bundle.mesh is not None:
        try:
            record = _store_asset(mesh_data, bundle.mesh.fileName, bundle.mesh.format, session)
        except SQLAlchemyError:
            logger.exception("Could not persist imported bundle mesh")
            raise
        asset_read = AssetRead(
            id=record.id,
            file_name=record.file_name,
            format=record.format,
            size_bytes=record.size_bytes,
            created_at=_aware(record.created_at),
        )
    return ConfigBundleImportRead(bundle=bundle, asset=asset_read)


@app.post(
    "/api/v1/projects/{project_id}/studies",
    response_model=StudyRead,
    status_code=status.HTTP_201_CREATED,
)
def create_study(project_id: str, payload: StudyCreate, session: Session = Depends(get_session)):
    if session.get(ProjectRecord, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    referenced_assets = {
        obstacle.asset_id for obstacle in payload.obstacles
        if isinstance(obstacle, MeshObstacle)
    }
    if referenced_assets:
        known_assets = set(
            session.scalars(
                select(AssetRecord.id).where(AssetRecord.id.in_(referenced_assets))
            ).all()
        )
        unknown_assets = sorted(referenced_assets - known_assets)
        if unknown_assets:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown obstacle asset IDs: {', '.join(unknown_assets)}",
            )
    record = StudyRecord(project_id=project_id, configuration=payload.model_dump(mode="json"))
    session.add(record)
    session.commit()
    session.refresh(record)
    return StudyRead(
        id=record.id,
        project_id=record.project_id,
        configuration=payload,
        created_at=_aware(record.created_at),
    )


@app.get("/api/v1/studies/{study_id}", response_model=StudyRead)
def get_study(study_id: str, session: Session = Depends(get_session)):
    record = session.get(StudyRecord, study_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Study not found")
    return StudyRead(
        id=record.id,
        project_id=record.project_id,
        configuration=StudyCreate.model_validate(record.configuration),
        created_at=_aware(record.created_at),
    )


@app.post("/api/v1/studies/{study_id}/jobs", response_model=JobRead, status_code=202)
def create_job(
    study_id: str,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
):
    if session.get(StudyRecord, study_id) is None:
        raise HTTPException(status_code=404, detail="Study not found")
    record = JobRecord(study_id=study_id)
    session.add(record)
    session.commit()
    session.refresh(record)
    background_tasks.add_task(_enqueue_job, record.id)
    return _job_read(record)


@app.get("/api/v1/jobs/{job_id}", response_model=JobRead)
def get_job(job_id: str, session: Session = Depends(get_session)):
    record = session.get(JobRecord, job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_read(record)


@app.post("/api/v1/jobs/{job_id}/cancel", response_model=JobRead)
def cancel_job(job_id: str, session: Session = Depends(get_session)):
    record = session.get(JobRecord, job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if record.status == "completed":
        raise HTTPException(status_code=409, detail="Completed jobs cannot be cancelled.")
    if record.status != "cancelled":
        if record.status not in ("queued", "running"):
            raise HTTPException(
                status_code=409,
                detail=f"Job cannot be cancelled from status: {record.status}.",
            )
        record.status = "cancelled"
        record.error = "Cancelled by user."
        session.commit()
        session.refresh(record)
    return _job_read(record)


@app.get("/api/v1/jobs/{job_id}/assessment-evidence")
def download_assessment_evidence(
    job_id: str,
    session: Session = Depends(get_session),
):
    record = _require_completed_job(job_id, session)
    study_record = session.get(StudyRecord, record.study_id)
    if study_record is None:
        raise HTTPException(
            status_code=409,
            detail="The completed job's study configuration is unavailable.",
        )
    if record.summary is None:
        raise HTTPException(
            status_code=409,
            detail="The completed job's summary is unavailable.",
        )

    artifact_path = _require_event_artifact(record)

    study = StudyCreate.model_validate(study_record.configuration)
    configuration = study.model_dump(mode="json")
    configuration_bytes = json.dumps(
        configuration,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    summary_bytes = json.dumps(
        record.summary,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    asset_manifest = []
    for asset_id in dict.fromkeys(
        obstacle.asset_id for obstacle in study.obstacles
        if isinstance(obstacle, MeshObstacle)
    ):
        asset = session.get(AssetRecord, asset_id)
        if asset is None:
            raise HTTPException(
                status_code=409,
                detail=f"Referenced obstacle asset {asset_id} is unavailable.",
            )
        asset_path = _asset_path(asset)
        if not asset_path.is_file():
            raise HTTPException(
                status_code=409,
                detail=f"Referenced obstacle file for asset {asset_id} is unavailable.",
            )
        asset_manifest.append({
            "asset_id": asset.id,
            "file_name": asset.file_name,
            "format": asset.format,
            "size_bytes": asset.size_bytes,
            "sha256": _sha256_file(asset_path),
        })

    summary = record.summary
    iec_assessment = summary.get("iec_assessment") or {}
    dossier = {
        "dossier_schema_version": 1,
        "assessment_status": "screening_only",
        "certification_decision": "not_provided",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "job_id": record.id,
        "study_id": study_record.id,
        "assessment_context": {
            "status": "not_recorded",
            "note": (
                "The study schema does not record aviation, port/marine, or other "
                "receptor-use classifications. A qualified reviewer must establish "
                "the applicable receptor context and criteria."
            ),
        },
        "software_provenance": {
            "api_version": app.version,
            "calculation_model_version": summary.get("model_version"),
            "source_revision": None,
            "source_revision_note": "The running build does not expose a source revision.",
        },
        "recorded_times": {
            "job_created_at": _aware(record.created_at).isoformat(),
            "study_created_at": _aware(study_record.created_at).isoformat(),
            "calculation_completed_at": summary.get("calculated_at"),
        },
        "integrity": {
            "hash_algorithm": "SHA-256",
            "study_configuration_sha256": hashlib.sha256(
                configuration_bytes
            ).hexdigest(),
            "job_summary_sha256": hashlib.sha256(summary_bytes).hexdigest(),
            "event_artifact_sha256": _sha256_file(artifact_path),
            "obstacle_assets": asset_manifest,
            "signature": None,
            "note": (
                "Hashes support byte/content consistency checks only. They are not "
                "digital signatures, trusted timestamps, or proof against tampering."
            ),
        },
        "study_configuration": configuration,
        "job_summary": summary,
        "standards_context": {
            "iec_62471": {
                "edition_reported_by_calculation": iec_assessment.get("edition"),
                "reference_spectrum": iec_assessment.get("reference_spectrum"),
                "status": "screening_only",
                "applicability_note": (
                    "Applicability to reflected solar radiation and this operational "
                    "context has not been independently established."
                ),
            },
            "icnirp": {
                "basis_reported_by_calculation": iec_assessment.get("icnirp_crosscheck"),
                "status": "separate_exposure_limit_screening",
            },
            "aviation_operational_criteria": "not_evaluated",
            "port_marine_operational_criteria": "not_evaluated",
        },
        "uncertainty_and_review": {
            "quantitative_uncertainty_budget": "not_provided",
            "independent_model_validation": "not_established",
            "independent_review_required": True,
            "review_gates": [
                "Confirm the current applicable jurisdictional and operational criteria.",
                "Confirm that the selected optical-exposure method applies to reflected sunlight.",
                "Review site inputs, receptor roles, geometry, material spectra, and visibility assumptions.",
                "Obtain independent validation and a justified uncertainty/sensitivity assessment.",
                "Have the competent authority or accredited conformity-assessment body determine acceptance.",
            ],
        },
        "limitations": [
            *summary.get("limitations", []),
            "This evidence dossier is unsigned and is not a safety certificate or conformity decision.",
            "Aviation and port/marine operational criteria are not evaluated by this calculation.",
            "The study does not capture receptor operational roles; reviewers must establish them.",
            "Quantitative model uncertainty and independent validation are not provided.",
        ],
    }
    return JSONResponse(
        content=dossier,
        headers={
            "Content-Disposition": (
                f'attachment; filename="assessment-evidence-{record.id}.json"'
            ),
        },
    )


@app.get("/api/v1/jobs/{job_id}/results", response_model=AnalysisEventsRead)
def get_job_results(
    job_id: str,
    offset: int = 0,
    limit: int = 100,
    session: Session = Depends(get_session),
):
    if offset < 0:
        raise HTTPException(status_code=422, detail="Offset must not be negative.")
    if not 1 <= limit <= 1000:
        raise HTTPException(status_code=422, detail="Limit must be between 1 and 1000.")
    record = _require_completed_job(job_id, session)
    artifact_path = _require_event_artifact(record)
    total = int((record.summary or {}).get("event_count", 0))
    events = []
    for index, event in enumerate(_iter_events(artifact_path)):
        if index < offset:
            continue
        if len(events) >= limit:
            break
        events.append(event)
    return AnalysisEventsRead(
        job_id=job_id,
        offset=offset,
        limit=limit,
        total=total,
        events=events,
    )


@app.get("/api/v1/jobs/{job_id}/results.csv")
def download_job_results(job_id: str, session: Session = Depends(get_session)):
    record = _require_completed_job(job_id, session)
    artifact_path = _require_event_artifact(record)
    fields = [
        "timestamp",
        "case",
        "array_id",
        "receptor_id",
        "solar_azimuth_deg",
        "solar_elevation_deg",
        "dni_w_m2",
        "incidence_deg",
        "reflectivity",
        "atmospheric_transmittance",
        "reflected_irradiance_w_m2",
        "distance_m",
        "sub_panel_index",
        "iec_reflectivity",
        "iec_reflected_irradiance_w_m2",
        "iec_atmospheric_transmittance",
        "iec_distance_m",
        "iec_alpha_rad",
        "iec_radiance_w_sr_m2",
        "iec_thermal_radiance_w_sr_m2",
        "iec_blue_radiance_w_sr_m2",
        "iec_blue_irradiance_w_m2",
        "iec_blue_branch",
        "iec_risk_thermal",
        "iec_risk_blue",
        "iec_risk_eye",
        "iec_tmax_thermal_s",
        "iec_tmax_blue_s",
        "iec_tmax_blue_status",
        "icnirp_thermal_radiance_w_sr_m2",
        "icnirp_thermal_elv_w_sr_m2",
        "icnirp_thermal_elv_ratio",
        "icnirp_thermal_elv_exceeded",
    ]

    def rows():
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        for event in _iter_events(artifact_path):
            writer.writerow(event)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="glare-events-{job_id}.csv"'},
    )


@app.get("/api/v1/jobs/{job_id}/results.jsonl.gz")
def download_job_event_artifact(job_id: str, session: Session = Depends(get_session)):
    record = _require_completed_job(job_id, session)
    artifact_path = _require_event_artifact(record)
    return FileResponse(
        artifact_path,
        media_type="application/gzip",
        filename=f"glare-events-{job_id}.jsonl.gz",
    )
