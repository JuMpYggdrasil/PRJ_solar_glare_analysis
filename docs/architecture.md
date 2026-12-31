# Architecture

## Runtime boundaries

`frontend/` is a browser application. It owns map editing, study setup, job monitoring, and result visualization. `backend/` owns the canonical study validation, persistence, background processing, scientific calculations, and artifact indexing. They communicate through the HTTP API, including the unversioned health endpoint; neither application imports code from the other.

The current deployment is local and single-user. SQLite stores project/study configuration, job state, result summaries, and artifact references. Event time series are stored as compressed JSONL artifacts in the managed data directory. API code uses SQLAlchemy sessions and models directly; separate repository interfaces are not currently implemented.

On Windows, `start-local.bat` is the convenience launcher. It checks Python/Node prerequisites, installs missing local dependencies on first use, then launches Uvicorn on `127.0.0.1:8000` and Vite on `127.0.0.1:5173` in separate command windows. The manual setup and usage workflow is documented in [development-manual.md](./development-manual.md). The launcher is for local development and does not add authentication or make the service safe to expose on a network.

## Project boundaries

- `backend/src/solar_glare/api.py`: HTTP routes, request/response validation, and the in-process job executor.
- `backend/src/solar_glare/persistence/`: SQLAlchemy models, session setup, and migration entry point.
- `backend/src/solar_glare/domain/`: versioned study and result data contracts.
- `backend/src/solar_glare/calculation/`: scientific logic, with no HTTP or database dependencies. `atmosphere.py` owns spectral Beer–Lambert/Kruse–Kim transmittance and uses the packaged reference spectrum.
- `frontend/src/App.tsx`: workspace tabs, map/PV/receptor/obstacle editing, job submission, and result views.
- `frontend/src/ObstacleEditor.tsx`: box, cylinder, and mesh placement editing and input validation.
- `frontend/src/FigureGallery.tsx`: current-job Figures 01–04.
- `frontend/src/configBundle.ts` and `frontend/src/geojson.ts`: strict workspace bundle and GeoJSON feature handling.
- `frontend/src/contourGrid.ts`: transient orthogonal receptor-grid generation around PV footprints.
- `frontend/src/contourVisualization.ts`: categorical RG1/RG2/RG3 cell fills and boundary generation for completed contour jobs.
- `frontend/src/receptorGroupColors.ts`: deterministic receptor marker-outline colors keyed by the name prefix before `_`; visualization-only and independent of bundle data.
- `frontend/src/studyPayload.ts`: typed receptor payload serialization shared by standard and contour submissions.
- `frontend/src/ReflectivityView.tsx`: per-PV solar-weighted reflectivity curves, glare-incidence bands, and 1° risk histograms.
- `backend/src/solar_glare/calculation/profiling.py`: aggregate wall-clock timing and counters persisted in completed job summaries.

## Calculation execution

An accepted study is immutable for a job. A single-process thread worker executes queued jobs and persists progress, explicit errors, summaries, and a compressed JSONL event artifact. On service restart, queued and interrupted jobs are re-queued. Solar position and clear-sky DNI are computed once per study and shared across cases/receptors. Samples below the horizon or at/below the configured minimum DNI are filtered before reflection and receptor geometry. Sun vectors are reused by all receptors; each case computes reflected directions, incidence angles, and IEC reflectivity once per active time sample; and each receptor's panel/sub-panel angular footprint is prepared once for all time chunks. Active timestamp, DNI, solar-angle, and incidence arrays are reused without repeated DataFrame scalar lookups. Ray evaluation and artifact writing still use bounded time chunks and retain case/receptor/event ordering.

The current point-receptor geometry checks the finite rectangular panel's spherical angular footprint, expanded by the solar-disc and configured slope-error allowance. A per-job spatial index of active-sun directions provides conservative candidates before the exact spherical-rectangle test. Long panels are partitioned into at most eight covering footprints to reduce broad spherical-cone false positives, and empty time chunks are skipped without changing timestamp or candidate ordering. A batched cone prefilter limits exact sub-panel geometry to segments that can contain each parent hit. Incoming and outgoing obstacle rays are evaluated in bounded NumPy batches before exact event selection. IEC/ICNIRP quantities for visible candidates are evaluated once per receptor in scalar-equivalent batches, then deduplicated in timestamp/sub-panel order. Buffered JSONL writes preserve the same deterministic line bytes while avoiding one compressed write per event. Solar position and clear-sky DNI use bounded parallel branches for long intervals, and the two most recent per-site/interval solar series are cached in-process behind defensive DataFrame copies. This makes sequential standard and contour runs reuse immutable solar inputs when their site and interval match. Panel width follows the in-plane tilt direction; panel length lies along the row axis perpendicular to the facing azimuth. Optional mesh assets are uploaded into the managed data directory, while box and cylinder geometry is generated from study parameters. Occlusion is checked along both panel-to-sun and panel-to-receptor rays. Mesh intersection is currently a vectorized triangle scan; very large meshes can be slow.

Workspace bundle configuration is frontend state, but every submitted study is validated again by backend domain models. Bundle `schemaVersion: 2` carries site/study settings plus complete per-feature PV, receptor, and optional obstacle parameters. Shared PV geometry/material defaults are intentionally absent from version 2; each PV owns its geometry and optical parameters. Version 1 and older manifests are rejected instead of silently migrated.

The browser holds the active draft and job selection in memory. Loading a bundle replaces the current draft and clears its selected job; refreshing the page also loses that browser state. Backend projects, studies, jobs, mesh assets, and event artifacts remain in managed storage, but the current workspace has no previous-job browser. The Results site map is drawn from the current draft features and can therefore diverge from an older completed job after editing; the job summary and evidence remain tied to the submitted study.

IEC 62471-derived per-event retinal blue-light and thermal screening and a distinct ICNIRP 2013 steady-state thermal ELV comparison are included in completed job outputs. Blue-light screening selects the small-source irradiance or extended-source radiance branch using the current angular-subtense estimate and applies duration-dependent averaging. Completed summaries aggregate both pair-event occurrence and worst actual IEC-derived risk by site-local date and 30-minute bin. These are screening results, not validated or certified safety assessments; reflected PV sunlight is outside IEC 62471's stated lamp-source scope and ICNIRP does not use IEC risk-group labels. The backend does not calculate an interpolated spatial surface, although the frontend can display categorical RG cells/boundaries from a submitted contour receptor grid. The service is a local, single-user development deployment: do not expose it publicly without authentication, resource controls, and a separately managed worker.

Completed jobs can export an unsigned assessment-evidence JSON dossier with the study configuration, result summary, model/API versions, timestamps, and content checksums. The dossier is intended to support independent review; checksums are not signatures, and aviation/marine operational criteria, receptor roles, quantitative uncertainty, independent validation, and certification decisions are outside the current system.
