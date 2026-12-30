# API and data contracts

Application API routes are versioned below `/api/v1`; the health endpoint is `/health`. Geographic editing uses WGS84 GeoJSON; physical calculations use metric local coordinates and explicit metre/AGL fields. API timestamps must include an offset, align to a whole minute, and use an exclusive end.

For local development, start the API and frontend with the Windows `start-local.bat` launcher or follow the [development and usage manual](./development-manual.md).

## Endpoints

- `GET /health`: service readiness.
- `GET, POST /api/v1/projects`: list and create projects.
- `POST /api/v1/assets`: multipart GLB or self-contained GLTF mesh upload; returns an opaque asset ID.
- `GET /api/v1/assets/{asset_id}/content`: download a previously uploaded mesh.
- `POST /api/v1/config-bundles/import`: validate and import a portable `.sgap` ZIP bundle; returns its workspace manifest and a newly assigned asset ID when a mesh is included.
- `POST /api/v1/projects/{project_id}/studies`: validate and save a study configuration.
- `GET /api/v1/studies/{study_id}`: retrieve the saved configuration.
- `POST /api/v1/studies/{study_id}/jobs`: queue a local analysis job and return its job ID.
- `GET /api/v1/jobs/{job_id}`: retrieve job state, progress, summary, and explicit error details.
- `POST /api/v1/jobs/{job_id}/cancel`: cancel a queued or running job. Repeating the request on an already cancelled job is idempotent; completed jobs cannot be cancelled.
- `GET /api/v1/jobs/{job_id}/results?offset=0&limit=100`: retrieve a page of timestamped glare events.
- `GET /api/v1/jobs/{job_id}/results.csv`: stream all glare events as CSV.
- `GET /api/v1/jobs/{job_id}/results.jsonl.gz`: download the exact compressed JSONL event artifact whose checksum is in the dossier.
- `GET /api/v1/jobs/{job_id}/assessment-evidence`: download a JSON evidence dossier for independent review. This is unsigned screening evidence, not a certificate or conformity decision.

## Study contents

A study contains a site (latitude, longitude, timezone, altitude, air temperature for solar refraction, and optional Linke turbidity for pvlib Ineichen clear-sky DNI), a timezone-aware, whole-minute start/end interval, a minimum DNI, an optional atmospheric attenuation mode/visibility, one or more geolocated photovoltaic surfaces, receptors with AGL/aperture dimensions, optional primitive or uploaded-mesh obstacles, and design cases. Blank Linke turbidity preserves pvlib's climatological lookup. Each array's `sub_panel_groups` divides its length into equal contiguous row-axis segments for event attribution. Site altitude also configures the clear-sky DNI model; air temperature is used for solar-position refraction. Each placed object has an AGL value and a ground elevation relative to the study's local metric origin. Cases may override array azimuth and tilt.

The API schema also accepts optional `contour_grid` settings with explicit bounds, receiver-plane AGL, and spacing, but the current calculation does not generate contour results or use that field. The workspace's **Run contour** mode does not populate this field; it generates standard point receptors in the frontend and submits the existing receptor-based study contract.

Obstacles can be uploaded meshes, boxes, or vertical cylinders. A box has `shape: "box"`, positive finite `width_m`, `length_m`, `height_m`, geographic coordinates, `ground_elevation_m`, `base_height_agl_m`, and `yaw_deg`. At yaw 0° length points north and width east, with yaw increasing clockwise. A cylinder has `shape: "cylinder"`, positive finite `diameter_m` and `height_m`, geographic coordinates, `ground_elevation_m`, and `base_height_agl_m`. It is approximated with 64 sides. Both primitives use their geographic point as the base center, with base elevation equal to ground elevation plus AGL; neither needs an asset. Existing mesh obstacle payloads retain their original format. All obstacles are opaque to intersecting sample rays; partial shading and transparency are not modeled.

Obstacle uploads are limited to 50 MiB and one million triangles. GLTF uploads must embed buffers and images as data URIs; external resources are unsupported. Mesh local coordinates follow glTF's Y-up convention and are converted to ENU Z-up; the placed origin is at the configured ground elevation plus AGL. Yaw is clockwise from north. Jobs write compressed event artifacts in the app-managed data directory. Event endpoints are available only after successful completion. They return `409` when a completed job's managed event artifact is unavailable instead of attempting to read a missing file.

Project/study and asset identifiers are opaque UUIDs. API schemas are independent from UI component models; changes that break stored or external data require a schema/API version change.

## Portable workspace bundles

The web workspace saves a `.sgap` file as a ZIP containing `manifest.json` and, when an obstacle mesh is loaded, `assets/obstacle.glb` or `assets/obstacle.gltf`. The current manifest is `schemaVersion: 2`. It contains shared site/study/atmospheric settings and complete feature-specific data:

- every panel: ID, name, coordinates, height AGL, and a `panel` object with length, width, local-reference ground elevation, azimuth, tilt, glass type, ARC/substrate indices, design wavelength, sub-panel groups, and slope error;
- every receptor: ID, name, coordinates, height AGL, local-reference ground elevation, aperture width, and aperture height;
- every obstacle: placement and either box dimensions with `shape: "box"`, cylinder dimensions with `shape: "cylinder"`, or a mesh transform and local mesh metadata. Bundles containing only primitives need no mesh; a bundle with mesh obstacles embeds the shared mesh.

Backend asset IDs are deliberately excluded because they are local to one backend. Version 1 and older manifests are not migrated and are rejected. Missing per-feature PV or receptor settings, unsupported versions, unsafe paths, external GLTF resources, and invalid ranges are errors rather than compatibility fallbacks.

Import accepts `.sgap` or `.zip`, permits only the manifest and the declared obstacle file, validates the configuration and mesh, and assigns a new backend asset ID when a mesh is present. The bundle upload is limited to 52 MiB compressed; the manifest is limited to 1 MiB and embedded meshes retain the existing 50 MiB/one-million-triangle limits. Bundles contain configuration and an optional uploaded mesh, not job summaries or result artifacts. The downloadable example is the full-year 2025 `Map_Ta_Phut_az098_t015` configuration with one PV location, 64 receptors, and one opaque box obstacle.

Existing version 2 box and mesh bundles remain supported. Earlier application releases do not recognize cylinder obstacle data even though the bundle remains version 2.

## Results

Job summaries include per-case/receptor glare minutes, peak reflected irradiance, per-sub-panel winning-minute counts, IEC-derived retinal risk-group counts and minimum exposure-time estimates, the peak ICNIRP steady-state ELV ratio, sample/event counts, hourly and daily counts, date/time heatmap cells, downsampled annual `sun_path_points`, five-minute above-horizon `sun_path_reference_days` for March 21, June 21, and December 21 of each represented site-local year, sun-position event bins, per-array `reflectivity_curves` sampled from 0° through 89° incidence, the calculation model version, spectral plot data, and limitations. Each reflectivity curve may include `glare_incidence` with the actual event minimum/maximum, event/risk totals, and 1° risk-count bins aggregated after sub-panel deduplication across all cases/receptors for that PV. Each event row includes its winning `sub_panel_index` (zero-based), timestamp, solar angles, DNI, incidence, solar-weighted reflectivity and reflected irradiance, distances, IEC spectral reflectance/radiance/risk/Tmax fields, the selected `iec_blue_branch`, its nullable `iec_tmax_blue_s` and `iec_tmax_blue_status`, and ICNIRP thermal ELV comparison fields with explicit units. The blue branch is `small_source_irradiance` for source alpha below 0.011 rad and `extended_source_radiance` otherwise; both weighted blue irradiance and radiance remain available as diagnostics. A null blue `tmax` with status `unbounded` means the applicable IEC blue-light duration criteria do not yield a finite maximum; the UI caps only the plotted marker at 10,000 s and labels that state. Pair summaries contain branch counts and the minimum finite blue `tmax`; if all pair events are unbounded, the minimum is null with status `unbounded`. Event `distance_m` is receptor-to-ray-hit-point distance and is used by glare `atmospheric_transmittance`; `iec_distance_m` is receptor-to-winning-sub-panel-center distance and is used for IEC/ICNIRP spectral attenuation and source angular subtense. Pair-summary `panel_center_distance_m` is receptor-to-full-panel-center distance. Pair-minute totals are deduplicated across sub-panels. ICNIRP is an ELV cross-check, not an ICNIRP risk group. These are limited screening outputs: the modeled retinal channels, geometry-derived apparent-source-size estimate, and spectral approximations do not establish an in-scope IEC classification or full exposure assessment. The frontend can display categorical RG boundaries between submitted receptor-grid samples; the backend does not calculate interpolated spatial risk contours.

Successful job summaries also persist a backend-only `performance_profile`. It records `total_duration_ms`, cumulative `stages` with call counts and averages, operation counters, and timing per case/receptor pair. Operation counters include total, active, and skipped inactive solar samples. Stage timings may overlap because pair processing contains narrower geometry, occlusion, IEC, serialization, and aggregation stages. The profile is included automatically in the assessment-evidence dossier and its summary checksum. Timing uses `time.perf_counter` wall-clock measurements from the local process and is intended for comparing refactoring candidates, not as a repeatable benchmark or a safety output. The current frontend does not display it.

The assessment-evidence endpoint packages the schema-validated study configuration, job summary, calculation model/API versions, timestamps, SHA-256 checksums for the study configuration/summary/event artifact and referenced obstacle files, declared screening basis, limitations, and review gates. Hashes are unsigned consistency checks only, not trusted timestamps or proof against tampering. The current schema does not record receptor operational roles; aviation/marine criteria, quantitative uncertainty, independent validation, and reviewer decisions are not provided. The dossier cannot be used as a safety certificate.
