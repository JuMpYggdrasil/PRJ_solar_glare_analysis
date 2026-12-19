# Development and Usage Manual

This manual covers local setup, launching both services, using the workspace, running tests/builds, and common startup problems. For the calculation assumptions and scientific limitations, see [calculation-methodology.md](./calculation-methodology.md) and [iec-icnirp-physics-audit.md](./iec-icnirp-physics-audit.md).

## 1. Requirements

- Windows 10 or newer.
- Python 3.10 or newer. The one-click launcher expects the Python Launcher for Windows (`py`).
- Node.js 20.19+ or 22.12+ with npm.
- Internet access for the initial Python/npm package downloads.

The frontend is tested with the repository's `package-lock.json`; do not use a global TypeScript/Vite installation.

## 2. One-click startup

From the repository root, double-click `start-local.bat` or run:

```powershell
.\start-local.bat
```

The launcher:

1. Checks the supported Python and Node.js versions.
2. Creates `backend\.venv` and installs `backend[dev]` into it when the environment or project package is missing.
3. Runs `npm ci` if the frontend's Vite dependency is not installed.
4. Opens separate command windows for the API and Vite development server.
5. Opens the frontend in the default browser.

The launcher does not update packages on every run. If dependency manifests change, follow the manual update commands below.

Useful launcher options:

```powershell
.\start-local.bat --check
.\start-local.bat --help
```

The default local addresses are:

| Service | Address |
|---|---|
| Frontend | <http://127.0.0.1:5173> |
| API health | <http://127.0.0.1:8000/health> |
| API documentation | <http://127.0.0.1:8000/docs> |

Use **Ctrl+C** in both service windows to stop the API and frontend. Closing those windows also stops their processes. Do not expose the backend to a public or untrusted network; this local deployment has no authentication.

## 3. Manual setup and startup

If you prefer to install and launch services yourself, open two terminals at the repository root.

### Backend terminal

Create the environment and install dependencies once:

```powershell
py -3 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
```

Start the API:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn solar_glare.api:app --app-dir backend\src --host 127.0.0.1 --port 8000 --reload --reload-dir backend\src
```

The service applies database migrations during startup. Confirm readiness by opening <http://127.0.0.1:8000/health>; the expected response is `{"status":"ok"}`.

### Frontend terminal

Install dependencies once, then start Vite:

```powershell
Set-Location frontend
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

Open <http://127.0.0.1:5173>. By default, the frontend sends API requests to `http://127.0.0.1:8000`.

## 4. Using the workspace

1. Use the **Select / pan** tool by default. Select **+ Receptor**, **+ PV location**, or **+ Obstacle** before placing a new feature. Configure site/time/atmospheric settings in Study settings, and edit each PV or receptor through its marker/name.
2. Optionally upload a GLB or self-contained GLTF obstacle model and set its placement.
3. Use **Save config** to download a portable `.sgap` study bundle, or **Load config** to restore one.
   Only the current bundle format, `schemaVersion: 2`, is accepted. Version 1 and older bundles are rejected rather than migrated; complete per-PV and per-receptor parameters are required in every feature.
4. Submit the study and wait for its job status to become completed.
5. Review the **Overview**, **Site map**, **Sub-panels**, **Time patterns**, **Sun position**, **Events**, **IEC / ICNIRP**, **Figures 01–04**, and **Model notes** tabs.
6. Download the event CSV or the assessment-evidence JSON dossier for review.

The receptor and PV-location lists group names by the prefix before `_`; for example, `east1_route_1` and `east1_route_2` appear as `east1_*`. Edit one **Height AGL (m)** field to update every member of that group. Names without an underscore are shown as individual groups. **Default receptor height AGL** supplies the initial height for newly placed receptors; every receptor is then stored with its own complete parameters. PV locations receive complete per-feature defaults when added and are edited independently in the PV editor. Map tooltips show each feature's current AGL value. Ground elevation is relative to the calculation's local reference and is editable per PV/receptor; it is not an elevation above sea level. Changes affect new analyses, not previously completed jobs.

PV locations are drawn with a thick strip through their center along the configured panel length and orientation, with the location marker above it. For a tilted panel, the long axis is perpendicular to the panel-facing azimuth, matching the calculation geometry. At zero tilt the application retains the established north–south fallback axis.

The **Map** workspace tab is the default view. Click a receptor marker or its underlined name in the receptor list to edit that receptor's name, coordinates, AGL height, local-reference ground elevation, and aperture dimensions. The internal ID is displayed read-only. The aperture dimensions are persisted for future use, but the current calculation still treats receptors as points. The **Results** workspace tab contains completed-job outputs.

Click a PV marker or its name in the PV-location group to edit that PV location independently. The PV editor includes the internal ID, name, coordinates, length, width, height AGL, local-reference ground elevation, facing azimuth, tilt, glass type, ARC and substrate indices, design wavelength, sub-panel groups, and slope error. These PV parameters are intentionally not shown in Study settings. Version 2 rejects incomplete per-PV bundles; there are no hidden compatibility defaults for imported data.

In **Results > Time patterns**, the daily chart Y axis is pair-minutes per day. The heatmap Y axis is site-local time in 30-minute bins, with date on the X axis and color intensity showing the number of pair-events in each bin.

The Results page also provides the IEC-derived retinal blue-light/thermal screening and the separate ICNIRP steady-state thermal ELV comparison. The modeled angular source size is not a measured reflected-source boundary. These outputs are not a complete safety assessment, an IEC classification, or a certificate.

The **Sun position** tab overlays five-minute above-horizon paths for March 21, June 21, and December 21 of each analysis year on the annual sun-position plot. These curves are display-only and do not affect glare or IEC/ICNIRP results.

**Download example** provides an independently designed synthetic full-year 2025 `az098_e903_t15` bundle with complete version-2 per-feature data. In **Figures 01–04**, select a case, array and receptor to view plots drawn from the current job. The gallery intentionally includes only the site map, glare map, glare-producing sub-panels, and IEC risk summary. Figure 03 and Figure 04 show only pairs with positive glare minutes. Older completed jobs may need to be rerun when required summary fields are unavailable; this is separate from config-bundle version compatibility.

The application does not read files from `old_project` at runtime. Project code and data may be copied into this project when permitted by their licenses, including the locally packaged IEC reference spectrum; archived old-project figures are not used. User databases and result artifacts are not removed automatically.

## 5. Tests and production build

Backend tests use a temporary isolated database and artifact directory; they do not require or change the default application database.

Run the backend tests from the repository root:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests
```

Run the frontend unit tests and build:

```powershell
Set-Location frontend
node --test tests\chart-axes.test.mjs tests\map-features.test.mjs
npm run build
```

The production frontend files are written to `frontend\dist`. The development launcher runs Vite, not a production server.

## 6. Dependency updates

After changing `backend\pyproject.toml`, update the existing virtual environment from the repository root:

```powershell
backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
```

After changing `frontend\package.json` or `frontend\package-lock.json`, run:

```powershell
Set-Location frontend
npm ci
```

## 7. Data and configuration

By default, the backend stores its SQLite database, uploaded assets, and result artifacts under `backend\data`. The data directory is local application state and is not included in source control.

- `SOLAR_GLARE_DATA_DIR` changes the directory for database and managed files when no explicit database URL is set.
- `SOLAR_GLARE_DATABASE_URL` overrides the database connection URL. Managed artifacts still use `SOLAR_GLARE_DATA_DIR`.
- `VITE_API_BASE_URL` changes the frontend API origin when set in the Vite environment.

Set environment variables in the same terminal before starting the process. For example:

```powershell
$env:SOLAR_GLARE_DATA_DIR = "D:\SolarGlareData"
.\start-local.bat
```

Changing the data directory does not move existing data. Back up the database and artifact folders before manually relocating or removing them.

## 8. Troubleshooting

### The launcher reports a missing Python/Node/npm installation

Install Python 3.10+ with the Windows `py` launcher and Node.js 20.19+ or 22.12+ with npm. Close and reopen the terminal after installation, then run `.\start-local.bat --check`.

### A dependency installation fails

Check network access and package-manager output in the launcher window. Backend packages install only into `backend\.venv`; frontend packages install in `frontend\node_modules`. You can retry backend installation with the command in section 6 and frontend installation with `npm ci` from `frontend`.

### Port 8000 or 5173 is already in use

The API uses port 8000 and Vite uses port 5173. Stop the other process using the port, or change the corresponding port in the launch command and update the frontend API origin/CORS configuration as needed. The launched command windows show bind errors explicitly.

### The frontend opens but cannot reach the API

Check that `GET http://127.0.0.1:8000/health` returns `{"status":"ok"}`. If using a custom API origin, set `VITE_API_BASE_URL` before starting Vite and update the API's allowed CORS origins in `backend\src\solar_glare\api.py`.

### A prior analysis is missing after restarting

Confirm that the same `SOLAR_GLARE_DATA_DIR` and `SOLAR_GLARE_DATABASE_URL` are active. By default, data persists in `backend\data`.

### Stop or restart

Press **Ctrl+C** in each service window. If a window was closed without stopping cleanly, inspect its console or process before launching again; do not terminate unrelated processes by name.
