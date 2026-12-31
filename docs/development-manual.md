# Development and Usage Manual

This manual covers local setup, launching both services, using the workspace, running tests/builds, and common startup problems. A Thai-language walkthrough is available in [user-manual-th.md](./user-manual-th.md). For calculation assumptions and scientific limitations, see [calculation-methodology.md](./calculation-methodology.md) and [iec-icnirp-physics-audit.md](./iec-icnirp-physics-audit.md).

## 1. Requirements

- Windows 10 or newer.
- Python 3.10 or newer. The one-click launcher expects the Python Launcher for Windows (`py`).
- Node.js 20.19+ or 22.12+ with npm.
- Internet access for the initial Python/npm package downloads.
- Internet access for OpenStreetMap tiles when using the map background.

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

`--check` can create the virtual environment and install missing dependencies before reporting readiness; it is not a read-only check.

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

### Start a study

1. Start both services and open the frontend. Check that the header says **API connected**.
2. To start from an example, click **Download example**, then **Load config** and choose the downloaded bundle. It is the full-year 2025 `Map_Ta_Phut_az098_t015` study with one PV location, 64 receptors, and one opaque box obstacle; verify every coordinate and parameter before using it for a real-site assessment.
3. Alternatively, configure the project, site coordinates, timezone, and dates in the always-visible part of **Study settings**. Click the collapsed **Advanced settings** heading to show or hide air temperature, Linke turbidity, minimum DNI, atmospheric attenuation, visibility, attenuation wavelength, and the default receptor height AGL. Choose **+ PV location** and click the map; choose **+ Receptor** and click again to place at least one of each. Use **Select / pan** when navigating so that map clicks do not add features.
4. Click each PV or receptor marker or its name in the list and check its actual position, dimensions, and height. The PV map footprint draws all configured sub-panel boundaries and labels only the first and final segment (`SP1` and the final SP number). Enter local-reference ground elevations consistently; aerial imagery does not supply these values. The analysis uses a one-minute time step and excludes the interval end.
5. Add any obstacles using the steps below. Click **Save config** to download the draft before starting an analysis.
6. Click **Run analysis**, wait for the job to complete, and review the **Results** tabs. While a job is queued or running, **Cancel analysis** is available in the workspace and Results header; cancelling is idempotent and discards a partial artifact. Completed jobs cannot be cancelled. Download **CSV**, **Raw events**, and/or **Evidence dossier (JSON)** as needed; save these separately from the configuration. Use **Run contour** instead when a temporary receptor grid is more useful than the manually placed receptors.

### Run a receptor-grid contour study

The collapsed **Contour settings** panel appears below **Run contour**. Expand it to review or change the grid controls. **Run contour** creates an orthogonal grid around the combined projected footprint of all PV locations, expands that footprint by **Contour margin**, and uses **Contour receptor spacing** as the grid interval. Points inside or on a PV footprint are removed when **Exclude points inside PV footprints** is enabled. All generated receptors use **Contour receiver height AGL**, local-reference ground elevation 0 m, and the existing 0.01 m receptor aperture defaults.

Defaults are 200 m spacing, 2,000 m margin, 0 m receiver height, and 2,500 maximum receptors. The UI displays the generated point count before submission. If the grid would exceed the limit, no project, study, or job is created; increase spacing or reduce margin. Manual receptors remain in the editable draft but are not included in the contour job.

Generated receptors are job-local and are not added to **Save config** or GeoJSON. The contour job's configuration and evidence dossier still include the generated receptors because they were part of the submitted study. **Results > Contour map** displays transparent Exempt/RG1/RG2/RG3 grid cells and categorical boundary lines between adjacent receptor samples, alongside PV locations and obstacles. The case filter selects one case or the worst across all cases. Marker labels show each receptor's risk. The grid boundaries are screening visualization aids, not interpolated exposure boundaries. Refreshing or loading another config clears the display copy. No DEM terrain or spatial IEC risk interpolation is provided.

### Place and edit obstacles

1. Under **Obstacle shape**, select **Opaque box**, **Opaque cylinder**, or **Uploaded mesh**. Selecting a shape returns the map to **Select / pan**.
2. For a mesh, first upload a GLB or self-contained GLTF in **Obstacle mesh (GLB/GLTF)**. For a box or cylinder, no upload is required.
3. Click **+ Obstacle**, then click its intended position on the map. Add more if needed; explicitly return to **Select / pan** after placing features to avoid accidental additions.
4. Click an obstacle marker on **Map** or **Results > Site map** to edit its name, coordinates, and parameters. A box or cylinder footprint is also clickable. The obstacle list provides shape-specific numeric fields and **Remove**. Valid edits apply immediately; correct invalid fields before closing the editor.
5. Check every position, size, base height, and ground elevation, then save the config and run or rerun the analysis. Changing the draft does not recalculate a completed job.

All three types block an intersecting sample ray completely. This is not a model of transparency, partial shading, terrain, or every point across a receptor aperture. A map footprint is a two-dimensional aid, not a verified 3D obstruction or terrain model.

**Opaque box.** Defaults are 10 m wide × 10 m long × 10 m high. Its marker is the base center and the purple rectangle shows the rotated base footprint. Enter width, length, height, base height AGL, local-reference ground elevation, and yaw. At yaw 0° the length points north; yaw increases clockwise. Base elevation is ground elevation plus base height AGL.

**Opaque cylinder.** The default is a vertical cylinder 10 m in diameter and 10 m high. Enter diameter, height, base height AGL, and ground elevation; the marker is the base center. Both the footprint and opaque calculation geometry use a 64-sided approximation, not an exact circular surface. No cylinder yaw is needed.

**Uploaded mesh.** The map marker places the mesh's local origin at ground elevation plus base height AGL; enter the scale factor and yaw, pitch, and roll in addition to the base height and ground elevation. The original mesh may extend away from that origin, so verify its pivot, dimensions, units, and orientation outside the application. The map shows a marker, not a mesh footprint or a 3D preview. Use one self-contained mesh file, at most 50 MiB and one million triangles. All mesh placements in the current draft use the same uploaded file; uploading a different mesh changes all those placements, not just one. Previously submitted studies retain their existing asset references.

The box and cylinder are generated from parameters in [obstacles.py](../backend/src/solar_glare/calculation/obstacles.py), not from separate GLB/GLTF files. Their parameters are saved in `.sgap`; older application releases may not recognize the newer shapes.

### Check an obstacle with a before/after comparison

1. Start with a study without obstacles, save its `.sgap`, run it, and download the results. Record the settings and the per-case/receptor glare minutes or event counts shown in **Results > Overview**.
2. If the baseline has no glare events, use a scenario and interval that produce glare before drawing conclusions about obstruction. The downloadable example does not guarantee glare for every changed configuration or short interval.
3. Without changing the PV, receptor, site, interval, or atmospheric settings, add an obstacle at a plausible position and height on a candidate sun-to-panel or panel-to-receptor path. Save the new config under a different filename so the baseline is retained.
4. Run again and compare the same case/receptor and interval with the downloaded baseline. With all other calculation inputs unchanged, blocking can remove sampled events, but a particular placement is not guaranteed to change the result.
5. If results do not change, check the selected shape and its dimensions, location, AGL and ground elevation, time interval, and whether the blocker intersects the relevant ray paths. A single comparison does not establish physical accuracy or safety.

### Save, load, and export

**Save config** downloads a `.sgap` ZIP bundle containing the current workspace settings and complete per-feature parameters, plus the currently uploaded mesh if present. It does **not** contain completed job summaries or result artifacts. Keep the separately downloaded CSV/raw events and evidence dossier when results must be retained.

**Load config** accepts `.sgap` or `.zip`, validates it, and, after confirmation when the workspace has content, replaces the current draft and clears the displayed job. It switches the map tool to **Select / pan**. Backend records and artifacts from earlier jobs are not deleted. Only `schemaVersion: 2` is accepted: version 1 and older bundles are rejected rather than migrated, and every PV and receptor must have complete per-feature parameters. A bundle containing a mesh embeds the one shared file and receives a new backend asset ID when imported.

**Export GeoJSON** saves a GeoJSON FeatureCollection containing only editable map features. Coordinates use GeoJSON's `[longitude, latitude]` order while the application stores `[latitude, longitude]`. It includes names, IDs, complete PV/receptor parameters, obstacle primitive dimensions/transforms, and mesh placement metadata, but not the study settings, mesh bytes, jobs, results, or contour-generated receptors. **Import GeoJSON** validates the complete current per-feature schema and appends features with new IDs; it does not replace the draft or upload a mesh. Upload the single shared mesh separately before using imported mesh placements. Use `.sgap` for a portable complete workspace configuration and a separate results download for calculated output.

### Interpret and preserve results

The Results tabs are **Overview**, **Site map**, **Contour map** for contour jobs, **Sub-panels**, **Time patterns**, **Sun position**, **Events**, **Reflectivity**, **IEC / ICNIRP**, **Figures 01–04**, and **Model notes**. The Reflectivity tab shows each PV's solar-weighted reflectivity from 0° to 89° incidence and an explanatory incident/normal/reflected-ray diagram. It distinguishes reflectivity from the refractive indices used as model inputs. Select a PV to show a translucent min–max band and a 1° stacked histogram of detected glare events, colored by IEC-derived Exempt/RG1/RG2/RG3. The histogram combines all cases and receptors for that PV and is based on deduplicated event records, not a predicted all-condition glare interval. The Results site map shows the current editable draft features, so after an edit it can differ from the geometry used by the completed job. The saved job summary and evidence remain tied to the submitted study; rerun before interpreting the changed map as an analysis.

The browser keeps the active draft and selected job in memory. Refreshing or reopening the page does not restore them, and there is no previous-job browser in the current workspace. The backend retains its records and artifacts, but download the configuration and results before refreshing, loading another config, or starting another analysis. If a job ID was retained separately, the API can retrieve that job and its completed artifacts.

The receptor and PV-location lists group names by the prefix before `_`; for example, `east1_route_1` and `east1_route_2` appear as `east1_*`. Edit one **Height AGL (m)** field to update every member of that group. Names without an underscore are shown as individual groups. The list displays each receptor group's color dot, and receptor circle outlines use that same stable color in **Map**, **Results > Site map**, and **Results > Contour map**; fill color continues to represent glare intensity or IEC risk. This grouping is presentation-only and does not change IDs or `.sgap` data. **Default receptor height AGL** is under **Advanced settings** and supplies the initial height for newly placed receptors; every receptor is then stored with its own complete parameters. PV locations receive complete per-feature defaults when added and are edited independently in the PV editor. Map tooltips show each feature's current AGL value. Ground elevation is relative to the calculation's local reference and is editable per PV/receptor; it is not an elevation above sea level. Changes affect new analyses, not previously completed jobs.

PV locations are drawn with a thick strip through their center along the configured panel length and orientation, with the location marker above it. For a tilted panel, the long axis is perpendicular to the panel-facing azimuth, matching the calculation geometry. At zero tilt the application retains the established north–south fallback axis.

**Atmospheric attenuation** offers **None**, the original single-wavelength **Beer–Lambert**, and **Spectral Beer–Lambert**. Spectral mode uses the same visibility-based Kruse–Kim relation across 320–2500 nm, then returns one factor weighted by the packaged solar reference spectrum. The configured attenuation wavelength is not used in spectral mode.

The **Map** workspace tab is the default view. Click a receptor marker or its underlined name in the receptor list to edit that receptor's name, coordinates, AGL height, local-reference ground elevation, and aperture dimensions. The internal ID is displayed read-only. The aperture dimensions are persisted for future use, but the current calculation still treats receptors as points. The **Results** workspace tab contains completed-job outputs.

Click a PV marker or its name in the PV-location group to edit that PV location independently. The PV editor includes the internal ID, name, coordinates, length, width, height AGL, local-reference ground elevation, facing azimuth, tilt, glass type, ARC and substrate indices, design wavelength, sub-panel groups, and slope error. These PV parameters are intentionally not shown in Study settings. Version 2 rejects incomplete per-PV bundles; there are no hidden compatibility defaults for imported data.

**Smooth glass** uses the air/glass Fresnel interface. **Smooth glass with ARC** adds one quarter-wave anti-reflection coating with thickness `design_wavelength_nm / (4 × glass_index)` and uses interference between the air/ARC and ARC/substrate reflections. ARC is most effective near the design wavelength; it is not constant across all wavelengths or incidence angles. A simple starting estimate is `ARC index ≈ sqrt(substrate index)`, but measured module/glass specifications should be used for a real study. The scalar substrate index is retained in the complete configuration; the production solar-weighted curve uses wavelength-dispersive Cauchy substrate data rather than substituting that scalar value.

In **Results > Time patterns**, the daily chart Y axis is pair-minutes per day. The occurrence heatmap Y axis is site-local time in 30-minute bins, with date on the X axis and color intensity showing the number of pair-events in each bin. The IEC risk heatmap uses the same axes but colors each populated bin by the worst actual IEC-derived Exempt/RG1/RG2/RG3 risk in that bin; tooltips report the per-risk event counts. Older jobs without the IEC heatmap field must be rerun to generate it.

The Results page also provides the IEC-derived retinal blue-light/thermal screening and the separate ICNIRP steady-state thermal ELV comparison. The modeled angular source size is not a measured reflected-source boundary. These outputs are not a complete safety assessment, an IEC classification, or a certificate.

The **Sun position** tab overlays five-minute above-horizon paths for March 21, June 21, and December 21 of each analysis year on the annual sun-position plot. These curves are display-only and do not affect glare or IEC/ICNIRP results.

**Download example** provides the full-year 2025 `Map_Ta_Phut_az098_t015` bundle with complete version-2 data for one PV location, 64 receptors, and one opaque box obstacle. In **Figures 01–04**, select a case, array and receptor to view plots drawn from the current job. The gallery intentionally includes only the site map, glare map, glare-producing sub-panels, and IEC risk summary. Figure 03 and Figure 04 show only pairs with positive glare minutes. Older completed jobs may need to be rerun when required summary fields are unavailable; this is separate from config-bundle version compatibility.

Runtime code and data are resolved from this project or its declared dependencies. The IEC reference spectrum is packaged locally with the backend. User databases and result artifacts are not removed automatically.

## 5. Tests and production build

Backend tests use a temporary isolated database and artifact directory; they do not require or change the default application database.

Completed jobs retain a backend-only `performance_profile` in the job summary and evidence dossier. It records total/stage timings, sample counts, obstacle-ray work, event work, and per-case/receptor timings for future refactoring comparisons; it is not displayed by the frontend.

Run the backend tests from the repository root:

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests
```

Run the frontend unit tests and build:

```powershell
Set-Location frontend
node --test tests\chart-axes.test.mjs tests\map-features.test.mjs tests\obstacle-editor.test.mjs tests\contour-grid.test.mjs tests\contour-visualization.test.mjs tests\receptor-group-colors.test.mjs tests\reflectivity-view.test.mjs tests\study-payload.test.mjs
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

When launched from the repository root as above, the backend stores its SQLite database, uploaded assets, and result artifacts under `backend\data`. The default path is relative to the backend process's working directory. The data directory is local application state and is not included in source control.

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

The browser does not restore a selected job or unsaved draft after a refresh or restart. Confirm that the same `SOLAR_GLARE_DATA_DIR`, `SOLAR_GLARE_DATABASE_URL`, and backend working directory are in use; backend data remains there unless separately removed. Reload a previously saved `.sgap` to restore its configuration, not its results. The current UI cannot browse earlier jobs; use separately downloaded results or the API if the job ID was retained.

### An obstacle has no apparent effect

First confirm that the baseline contains glare and that the comparison kept the same study inputs. Check the obstacle's position, size, ground elevation, and height against the relevant ray paths; a map footprint alone does not demonstrate intersection. For meshes, verify the asset's origin, scale, and orientation, and remember that all mesh placements use the last uploaded file. Inspect any validation or job error shown in the workspace.

### Stop or restart

Press **Ctrl+C** in each service window. If a window was closed without stopping cleanly, inspect its console or process before launching again; do not terminate unrelated processes by name.
