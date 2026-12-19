# Architecture

## Runtime boundaries

`frontend/` is a browser application. It owns map editing, study setup, job monitoring, and result visualization. `backend/` owns the canonical study validation, persistence, background processing, scientific calculations, and artifact indexing. The only runtime integration is the versioned HTTP API; neither application imports code from the other.

The initial deployment is local and single-user. SQLite stores project/study configuration, job state, result summaries, and artifact indexes. Large time-series and grid outputs belong in chunked artifacts referenced by the database. Keep persistence behind repository interfaces so a later SQLite-to-PostgreSQL change does not leak into the domain or calculation packages.

On Windows, `start-local.bat` is the convenience launcher. It checks Python/Node prerequisites, installs missing local dependencies on first use, then launches Uvicorn on `127.0.0.1:8000` and Vite on `127.0.0.1:5173` in separate command windows. The manual setup and usage workflow is documented in [development-manual.md](./development-manual.md). The launcher is for local development and does not add authentication or make the service safe to expose on a network.

## Project boundaries

- `backend/src/solar_glare/api.py`: HTTP routes and request/response validation.
- `backend/src/solar_glare/persistence/`: SQLAlchemy models, session setup, and repositories.
- `backend/src/solar_glare/domain/`: versioned study and result data contracts.
- `backend/src/solar_glare/calculation/`: scientific logic, with no HTTP or database dependencies.
- `backend/src/solar_glare/jobs/`: durable job lifecycle and worker entry point.
- `frontend/src/App.tsx`: workspace tabs, map/PV/receptor/obstacle editing, job submission, and result views.
- `frontend/src/FigureGallery.tsx`: current-job Figures 01–04.
- `frontend/src/configBundle.ts` and `frontend/src/geojson.ts`: strict workspace bundle and GeoJSON feature handling.

## Calculation execution

An accepted study is immutable for a job. A single-process thread worker executes queued jobs and persists progress, explicit errors, summaries, and a compressed JSONL event artifact. On service restart, queued and interrupted jobs are re-queued. Solar position and clear-sky DNI are computed once per study and shared across cases/receptors; ray evaluation and artifact writing use bounded time chunks.

The current point-receptor geometry checks the finite rectangular panel's spherical angular footprint, expanded by the solar-disc and configured slope-error allowance. Panel width follows the in-plane tilt direction; panel length lies along the row axis perpendicular to the facing azimuth. Optional mesh assets are uploaded into the managed data directory. Mesh occlusion is checked along both panel-to-sun and panel-to-receptor rays. Mesh intersection is currently a vectorized triangle scan; very large meshes can be slow.

Workspace bundle configuration is frontend state, but every submitted study is validated again by backend domain models. Bundle `schemaVersion: 2` carries site/study settings plus complete per-feature PV, receptor, and optional obstacle parameters. Shared PV geometry/material defaults are intentionally absent from version 2; each PV owns its geometry and optical parameters. Version 1 and older manifests are rejected instead of silently migrated.

IEC 62471-derived per-event retinal blue-light and thermal screening and a distinct ICNIRP 2013 steady-state thermal ELV comparison are included in completed job outputs. Blue-light screening selects the small-source irradiance or extended-source radiance branch using the current angular-subtense estimate and applies duration-dependent averaging. These are screening results, not validated or certified safety assessments; reflected PV sunlight is outside IEC 62471's stated lamp-source scope, ICNIRP does not use IEC risk-group labels, and spatial contours are not generated. The service is a local, single-user development deployment: do not expose it publicly without authentication, resource controls, and a separately managed worker.

Completed jobs can export an unsigned assessment-evidence JSON dossier with the study configuration, result summary, model/API versions, timestamps, and content checksums. The dossier is intended to support independent review; checksums are not signatures, and aviation/marine operational criteria, receptor roles, quantitative uncertainty, independent validation, and certification decisions are outside the current system.
