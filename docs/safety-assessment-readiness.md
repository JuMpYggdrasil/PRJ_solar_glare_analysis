# Safety-assessment readiness: standards and evidence gaps

## Status and scope

SolarGlareAnalysis is a screening and decision-support tool. IEC 62471 / ICNIRP calculations and agreement with another implementation do not establish conformity, independent validation, or safety. This document maps initial standards leads for reflected-solar glare affecting aviation and port/coastal-marine operations, starting internationally and then considering Thailand. It is not a legal opinion or a safety approval.

The application cannot issue a safety certificate. Any conformity or safety decision belongs to the competent authority, qualified specialists, and, where required, an appropriately accredited conformity-assessment body.

## Initial standards and authority map

| Source | Relevance | What it does not establish for this project |
|---|---|---|
| IEC 62471:2006 / BS EN 62471:2008; [IEC Webstore](https://webstore.iec.ch/) | Existing code reports photobiological risk-group and exposure-time screening using this edition. The exact licensed clauses, applicability to reflected sunlight, and calculation assumptions require review by a qualified photobiological-safety specialist. | Software consistency and a displayed risk group do not prove compliance, applicability to PV reflections, or operational safety at an airport or port. |
| IEC 60904-3:2019 | The current code uses its direct reference spectrum as a PV input to spectral weighting. | A reference spectrum is not an exposure limit, a glare acceptance criterion, or a certification procedure. |
| [ICNIRP 2013 visible and infrared radiation recommendations](https://www.icnirp.org/cms/upload/publications/ICNIRPVisible_Infrared2013.pdf) | The current code reports a separate steady-state retinal-thermal exposure-limit cross-check. | ICNIRP guidance is not itself a site approval or airport/port operational glare assessment. The code's implementation and conditions of use need independent expert validation. |
| [FAA 2021 policy, Federal Register 86 FR 25801](https://www.federalregister.gov/documents/2021/05/11/2021-09862/federal-aviation-administration-policy-review-of-solar-energy-system-projects-on-federally-obligated-airports) | A primary regulator example for airport solar ocular-impact review. It focuses on federally obligated towered US airports and ATCT personnel, encourages an ocular analysis, and replaced the 2013 interim policy. It does not mandate or endorse one analysis tool. | It is US-specific, limited in scope, and cannot be treated as Thai or universal aviation law. The older 2013 interim policy and its former tool requirements must not be presented as current FAA requirements. |
| [IMO COLREGs 1972 overview](https://www.imo.org/en/about/conventions/pages/colreg.aspx) | The Convention addresses vessel collision prevention, lookout, safe speed, navigation lights, and signals. A port/marine assessment must consider the actual vessel and navigation context with the relevant authorities. | The IMO overview does not provide a PV-reflected-sunlight measurement method or quantitative ocular-glare acceptance threshold. This survey does not establish that no other national or port rule exists. |
| Thailand: CAAT, Marine Department, and the affected port/airport authority | These authorities must confirm applicable Thai aviation, navigation, planning, and project-approval conditions for a specific site. | No Thailand-specific reflected-solar-glare rule or acceptance threshold has been confirmed in this initial survey. Local requirements remain an open regulatory question; do not infer that none exist. |
| ISO/IEC 17025, ISO/IEC 17020, ISO/IEC 17065; Thai Bureau of Laboratory Accreditation (BLA) | Candidate conformity-assessment routes to investigate: testing/calibration laboratory competence, inspection bodies, and product/process/service certification bodies. BLA is a Thai laboratory-accreditation lead. | These are different conformity-assessment functions. Accreditation of a laboratory or inspection body does not certify this software or automatically validate this calculation. The required scheme, scope, and accredited body must be agreed with the purchaser/regulator. |

## Current system gaps

- The focused physical-model audit in [iec-icnirp-physics-audit.md](./iec-icnirp-physics-audit.md) found that IEC 62471's stated scope is lamps and electrically powered incoherent broadband sources, while PV-reflected sunlight is outside that stated scope. Current groups are therefore IEC-derived screening analogies, not an in-scope IEC classification.
- The angular source size is currently estimated from parent-array geometry rather than measured from the reflected apparent source. The IEC thermal result and ICNIRP ratio are materially sensitive to this input; the correct reflected-source extent has not been established.
- Only retinal blue-light and thermal channels are calculated. Actinic UV, near-UV, ocular IR, weak-visual-stimulus retinal thermal, and skin hazards are not assessed. The blue-light small-source/extended-source and duration branches are implemented, but remain dependent on the unvalidated source-size estimate described in the audit report.
- Spectral hazard inputs are approximations: wavelength-dependent module reflectance and path transmittance are not integrated jointly. The ICNIRP result is a steady-state thermal cross-check, not cumulative or complete exposure analysis.
- Study data do not identify receptor roles such as control-tower cab, aircraft approach path, vessel bridge, or port worker. The evidence dossier therefore marks operational context as unrecorded.
- Current IEC/ICNIRP results are based on modeled Fresnel reflectance and the configured reference spectrum; module-specific measured spectra and independent measurements are not part of a study.
- The model has not been independently validated for this safety use. Software regression tests do not provide physical or safety validation.
- No quantitative uncertainty budget, independently justified safety margin, acceptance decision, or accredited review workflow exists.
- Obstacle geometry and placement depend on user input. Occlusion uses representative sample rays and opaque surfaces; it does not model terrain, transparency, or partial shading. The vertical cylinder is a 64-sided approximation. Synthetic tests do not establish independent real-world validation.
- Receptors are point samples; aperture dimensions are currently ignored in hit testing. The Run contour map is a categorical visualization between sampled receptors, not an interpolated or validated spatial IEC risk contour.
- Aviation and port/marine operational criteria are not evaluated. The code cannot infer whether a site's geometry, operational role, local rules, or use conditions are safe.
- Runtime source revision/build digest and digital signature are not yet recorded. The evidence endpoint emits SHA-256 consistency checks only; these are unsigned and do not provide tamper-proof provenance.

## Evidence dossier

Completed jobs expose `GET /api/v1/jobs/{job_id}/assessment-evidence` and a Results-page download. The JSON dossier contains:

- The schema-validated study configuration, complete job summary, model/API versions, calculation/job/study times, and referenced obstacle file metadata.
- SHA-256 hashes of the normalized study configuration and job summary, exact compressed event-artifact bytes (downloadable from `GET /api/v1/jobs/{job_id}/results.jsonl.gz`), and obstacle-file bytes.
- The IEC/ICNIRP basis reported by the calculation, known limitations, an explicit `screening_only` status, and a `not_provided` certification decision.
- Explicit open review gates for applicable criteria, applicability of the optical method, site/receptor assumptions, independent validation/uncertainty analysis, and authority/accredited-body acceptance.

The hashes are not signatures or trusted timestamps, and a checksum does not authenticate the publisher. The dossier is supporting evidence, not a certificate, safety claim, or substitute for an assessor's report.

Box and cylinder parameters are included in the study configuration; they have no separate obstacle asset file. The obstacle-file metadata and hashes apply to referenced uploaded meshes.

## Required independent work before any safety/conformity claim

1. Obtain and review the current authoritative editions and jurisdiction-specific instruments with the responsible aviation/maritime authorities and qualified experts. For Thailand, confirm the applicable CAAT, Marine Department, port/airport, and accreditation requirements in writing.
2. Define intended receptor roles, operational scenarios, exposure durations, permitted criteria, and acceptance authority. Separate ocular exposure from aviation/navigation performance and other hazards.
3. Independently review every equation and assumption against applicable licensed standards and the actual reflected-sunlight use case; do not infer validity from implementation consistency alone.
4. Validate geometry, material/spectral inputs, atmosphere, and outputs against independent analytical benchmarks and traceable measurements on representative modules and viewing conditions.
5. Develop and justify sensitivity/uncertainty budgets and any conservative decision margins with the independent assessor; the current code does not supply these.
6. Establish controlled releases/source revisions, reproducible environments, signed reports or a trusted external signing process, change control, and review records if required by the selected assessment scheme.
7. Preserve the software regression invariants documented in [calculation-methodology.md](./calculation-methodology.md); they remain separate from normative compliance and physical validation.

## References

- IEC Webstore: [webstore.iec.ch](https://webstore.iec.ch/)
- ICNIRP: [Guidelines on Limits of Exposure to Incoherent Visible and Infrared Radiation (2013)](https://www.icnirp.org/cms/upload/publications/ICNIRPVisible_Infrared2013.pdf)
- FAA: [Federal Register policy, 2021-09862](https://www.federalregister.gov/documents/2021/05/11/2021-09862/federal-aviation-administration-policy-review-of-solar-energy-system-projects-on-federally-obligated-airports)
- IMO: [Convention on the International Regulations for Preventing Collisions at Sea (COLREGs)](https://www.imo.org/en/about/conventions/pages/colreg.aspx)
- Thailand BLA: [Bureau of Laboratory Accreditation](https://bla.dss.go.th/)
- Thailand aviation authority: [Civil Aviation Authority of Thailand](https://www.caat.or.th/)
