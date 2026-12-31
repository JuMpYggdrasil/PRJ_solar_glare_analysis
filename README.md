# SolarGlareAnalysis

A local-first solar-glare analysis workspace. The React frontend communicates with a FastAPI backend over a versioned HTTP API. The backend validates studies, runs the calculations, persists results, and serves event and assessment-evidence downloads.

## Quick start on Windows

Requirements:

- Windows 10 or newer.
- Python 3.10 or newer, installed with the **Python Launcher for Windows** (`py`).
- Node.js 20.19+ or 22.12+ with npm.
- Internet access for the first dependency installation.

Double-click [`start-local.bat`](./start-local.bat), or run it from Command Prompt/PowerShell:

```powershell
.\start-local.bat
```

On first use, the launcher creates `backend\.venv`, installs the backend's declared development dependencies there, and runs `npm ci` if the frontend dependencies are missing. It then opens the backend and frontend in separate command windows and opens the frontend in your browser.

- Frontend: <http://127.0.0.1:5173>
- API health: <http://127.0.0.1:8000/health>
- Interactive API docs: <http://127.0.0.1:8000/docs>

Stop each service with **Ctrl+C** in its command window, or close those windows. The launcher binds to `127.0.0.1`; it is intended for local use, not LAN or public access.

Use `.\start-local.bat --check` to verify prerequisites and dependencies without launching the services. The check may create the virtual environment and install missing packages. Use `.\start-local.bat --help` for launcher options. If `package.json` or `package-lock.json` changes, update the frontend dependencies with `npm ci` from `frontend`; if `backend\pyproject.toml` changes, update the virtual environment with `backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"` from the repository root.

For manual setup, usage, troubleshooting, data locations, tests, and build instructions, see the [Development and Usage Manual](./docs/development-manual.md).
For a Thai-language study and obstacle walkthrough, see the [Thai user guide](./docs/user-manual-th.md).

## Project layout

- `frontend/`: React/TypeScript workspace, map editors, result views, and generated figures.
- `backend/`: FastAPI service, Python calculation package, tests, and local virtual environment.
- `docs/`: architecture, API contracts, calculation methodology, physics audit, safety-readiness notes, and the development manual.
- `examples/sample-study/`: sample study configurations.

## Current capabilities

The workspace provides a default **Map** tab and a **Results** tab. **Select / pan** is the safe default map tool, including after loading a config; adding a receptor, PV location, or obstacle requires explicitly choosing that tool. Receptor, PV, and obstacle markers open per-feature editors, as do box and cylinder footprints. PV footprints show every configured sub-panel boundary and label only the first and last segment (`SP1` and the final SP number). PV locations store their own geometry, AGL/ground elevation, azimuth, tilt, glass/ARC, wavelength, sub-panel count, and slope error; receptors store their own location, AGL/ground elevation, and aperture dimensions. Receptor and PV lists group names by the prefix before `_` for bulk AGL edits. Receptor marker outlines use a consistent, distinct color per receptor-name group on the Map, Site map, and categorical Contour map.

**Study settings** keeps the primary project, site, and interval fields visible. Air temperature, Linke turbidity, minimum DNI, attenuation mode, visibility, attenuation wavelength, and default receptor height are in the collapsed-by-default **Advanced settings** panel. Atmospheric attenuation supports **None**, the original single-wavelength **Beer–Lambert** mode, and **Spectral Beer–Lambert**, which integrates Kruse–Kim transmittance over 320–2500 nm and weights it by the packaged solar reference spectrum. **Run contour** has its own collapsed-by-default **Contour settings** panel beneath the button. It creates a temporary orthogonal receptor grid around all PV footprints and submits that grid instead of the manually placed receptors. It does not alter the editable draft or `.sgap`; Results includes a **Contour map** with transparent RG1/RG2/RG3 regions and categorical boundaries, but it does not perform terrain-aware interpolation or create a safety contour.

Portable `.sgap` study bundles use strict `schemaVersion: 2`. Complete per-PV and per-receptor parameters are required, and version 1/older bundles are rejected rather than migrated. The workspace supports opaque box and cylinder obstacles and uploaded GLB or self-contained GLTF obstacles, submits analysis jobs, cancels queued/running jobs, inspects results, and exports event CSVs and an assessment-evidence JSON dossier. Results include glare events, sub-panel attribution, occurrence and actual IEC-risk date/time heatmaps, time patterns with labeled axes, an annual sun path with orientation axes, per-PV solar-weighted reflectivity curves, a 1° glare-incidence histogram over the actual completed job, IEC 62471-derived retinal blue-light/thermal screening, a separate ICNIRP 2013 steady-state retinal-thermal ELV cross-check, and a current-job figure gallery containing Figures 01–04.

Save a `.sgap` to preserve the workspace configuration and any uploaded mesh; it does not contain job results. GeoJSON exports/imports map features only and requires complete current schema data. Download results separately before refreshing or loading another config: the browser workspace does not restore a previous job automatically, although the backend retains saved jobs and artifacts. See the [usage manual](./docs/development-manual.md) for the complete workflow.

Blue-light assessment uses the small-source irradiance branch or extended-source radiance branch according to the modeled angular subtense. It applies the duration-dependent averaging rules, preserves a no-finite-limit value as `null` with an explicit status, and caps only the chart marker at 10,000 seconds for display.

The downloadable example is the full-year 2025 `Map_Ta_Phut_az098_t015` configuration with one PV location, 64 receptors, one opaque box obstacle, azimuth 98°, tilt 15°, solar-weighted smooth ARC reflectance, and Beer–Lambert attenuation. Its coordinates and parameters demonstrate the Map Ta Phut workflow but still require verification before use for a real-site assessment.

## Scientific limitations

IEC 62471 is scoped to lamps and electrically powered incoherent broadband sources; PV-reflected sunlight is outside that stated scope. IEC-derived results are screening analogies, not an IEC classification or safety certification. Only retinal blue-light and thermal channels are modeled. The apparent-source angular subtense is estimated from parent-array geometry rather than measured from the reflected image, and spectral reflectance/path transmission remain approximations. The ICNIRP output is a limited steady-state thermal ELV comparison and does not apply ICNIRP source-size rules independently. See the [calculation methodology](./docs/calculation-methodology.md), [IEC/ICNIRP physics audit](./docs/iec-icnirp-physics-audit.md), and [safety-assessment readiness](./docs/safety-assessment-readiness.md).

## Map tiles

The map uses Leaflet with the OpenStreetMap tile service and no API key. Public OSM tile servers have a usage policy and capacity limits; do not treat them as an unrestricted production tile CDN. Select a compliant tile provider or host tiles for deployments with material traffic.
