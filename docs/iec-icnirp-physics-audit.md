# IEC / ICNIRP physical-model audit

## Conclusion

The current results are **not yet a validated determination of all hazards**. They can be used as preliminary, IEC-derived retinal blue-light and thermal screening, but the shown risk groups, exposure times, and ICNIRP ratio should not be read as a complete or in-scope standards assessment. Legacy agreement proves regression consistency only.

The glare-event geometry, timestamps, totals, and winning-sub-panel attribution are separate from these spectral screening calculations. They were not changed by this audit.

## Findings

### 1. IEC 62471 is being used outside its stated source scope

IEC 62471:2006 describes evaluation and classification of lamps and lamp systems, including electrically powered incoherent broadband sources. Specular sunlight reflected from a PV array is not itself an electrically powered lamp source. The calculations may be useful as an analogy, but the resulting labels are not an IEC classification for this use case. The UI and job limitations now state that distinction.

Reference: [IEC Webstore, IEC 62471:2006](https://webstore.iec.ch/en/publication/7076), scope description.

### 2. The angular source size is not established by the current geometry

IEC 62471 describes angular subtense as the apparent source seen by the eye; its measurement method identifies the source boundary from the 50% emission points. Mirrors can change apparent source size. The implementation instead uses the parent PV array's physical width and length, divided by the winning-sub-panel-center distance, with a projected width term. This is a geometry proxy, not the measured angular extent of the reflected apparent source. It also does not determine the 50% emission boundary after finite-array clipping and slope-error blur.

This is a material issue: alpha is used in the IEC thermal exposure limit and in the ICNIRP ELV ratio, and alpha below 0.011 rad selects IEC's small-source blue-light path. Different assumptions about the reflective footprint can materially change the predicted thermal risk and exposure time. Such sensitivity comparisons are not a validated source-size correction.

References: IEC 62471 clauses 3.2, 4.2.2, and 5.2.3; ICNIRP 2013 sections on apparent-source angular subtense and retinal thermal limits. These definitions do not by themselves determine the reflected PV image size; that requires an appropriate optical model or radiometric measurement.

### 3. The displayed channels are incomplete

The implementation calculates retinal blue-light and retinal thermal channels. It does not calculate actinic UV, near-UV, ocular IR, weak-visual-stimulus retinal thermal, or skin exposure. Therefore, the overall label is only the worst of two modeled retinal channels, not a complete IEC photobiological risk-group classification or an all-hazard finding.

### 4. Spectral inputs remain approximations

The model uses a reference solar spectrum and a scalar solar-weighted reflectance over 320–2500 nm, then applies precomputed action-spectrum factors. It does not integrate measured module reflectance and wavelength-dependent reflected-path transmittance jointly with each action spectrum. The current atmosphere configuration evaluates attenuation at one wavelength. This approximation can bias blue and thermal channels in different directions and has not been independently bounded.

### 5. Remaining duration/input limitations

- IEC blue-light risk-group and `tmax` calculations now use the small-source irradiance branch or extended-source radiance branch according to alpha. The extended-source radiance is averaged over the duration-dependent IEC field of view, and the long-duration criterion is applied. A null `tmax` with status `unbounded` means no finite maximum under that blue-light branch; the UI caps its chart marker at 10,000 s for display only.
- The ICNIRP display is a steady-state retinal-thermal ELV ratio only; it is not cumulative exposure over an event sequence and does not evaluate all ICNIRP channels. It currently reuses IEC alpha bounds, although ICNIRP defines its own point-source minimum. This is a further reason to treat the ratio as a limited cross-check.

## Corrected calculation defect

ICNIRP 2013 defines retinal thermal weighting over 380–1400 nm. The previous implementation assigned a nonzero 0.01 weight below 380 nm. This audit changed the ICNIRP weight to zero outside the stated band and added a wavelength-boundary test. The packaged-reference factor is now 0.5863030882172622 instead of the legacy value 0.5865; this small difference is a standards-driven correction, not a parity target. This task also completed IEC blue-light small-source/extended-source duration handling; the source-size model itself remains a separate unresolved limitation.

## Verification at the time of this audit

- Full backend test suite: 48 passed (two third-party deprecation warnings).
- Frontend production build and 3 frontend unit tests: passed.
- Historical full-year runs of external comparison cases found agreement in event timestamps, receptor identities and per-event winning-sub-panel attribution. Those comparison cases are not bundled with the application.
- The blue-light duration-branch implementation is intentionally not required to reproduce legacy blue-light risk/tmax values. The full-year comparison verifies glare and sub-panel regression invariants, not physical validity of the IEC-derived hazard outputs.
- Verified that event/API/CSV data preserve null `tmax` and its `unbounded` status; the results chart labels the 10,000 s marker cap as presentation-only.

## Current verification

The audit counts above are a historical snapshot of that focused change. The current branch has expanded obstacle, contour, profiling, GeoJSON/config, and reflectivity-result coverage. Current verification is 72 backend tests and 22 frontend tests, with a successful frontend production build. These tests remain software regression evidence, not independent scientific or safety validation.

## Required next work

1. Define and validate the reflected apparent-source model, including finite panel boundaries and slope-error blur, against radiometric images or an independent optical reference; do not infer alpha from panel dimensions alone.
2. Determine whether IEC-derived screening is an appropriate comparator for PV-reflected sunlight and which additional hazards/standards apply.
3. Replace scalar spectral assumptions with traceable spectral reflectance and wavelength-dependent path transmission, or document and quantify a justified conservative bound.
4. Apply ICNIRP's source-size and exposure-duration rules independently from IEC before presenting that cross-check as standards-based.

The audit does not recommend changing the legacy-matched glare-event or sub-panel calculations.

## References

- [IEC 62471:2006, IEC Webstore](https://webstore.iec.ch/en/publication/7076)
- [ICNIRP 2013, Guidelines on Limits of Exposure to Incoherent Visible and Infrared Radiation](https://www.icnirp.org/cms/upload/publications/ICNIRPVisible_Infrared2013.pdf)
- Historical clause review used licensed local reference extracts that are outside the application runtime and are not bundled with or read by the project. The current application depends only on its packaged IEC reference spectrum for numeric spectral integration.
