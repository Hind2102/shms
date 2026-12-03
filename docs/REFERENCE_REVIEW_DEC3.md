# SHMS reference and risk-scoring review — 3 December 2026

This review checks the material interpretation of the proposed reference mapping against selected official sources. It is not a legal register, a compliance assessment, or verification of every clause of every listed standard. No application code was changed by this review.

## Findings to apply

| Topic | Recommended correction |
|---|---|
| Jurisdiction | Replace “In the UAE the governing framework is ADOSH-SF” with “For this Abu Dhabi refinery project, ADOSH-SF is the local framework used for the design, alongside applicable UAE and Abu Dhabi requirements.” ADPHC describes its authority and framework at Abu Dhabi Emirate level. OSHA and HSE references do not establish local legal applicability. |
| ISO wording | Replace “SHMS implements that process” with “SHMS provides software features that support selected management-system activities.” A reporting app, reference table or dashboard does not by itself satisfy an organisation's ISO 45001 obligations. A foreign-law cross-reference is not a determination of applicable legal requirements under clause 6.1.3. |
| Source-check statement | Do not state that all section numbers were checked against full published texts by this review. The official ISO product page confirms the 2018 standard and its 2024 amendment, but the complete licensed clause text was not available in this review. Retain the author's clause numbers as a proposed cross-reference pending that check. |
| PPE and chemical exposure | The OSHA references to 1910.132, .133, .135 and .138 are appropriate starting points. For the caustic eye/glove examples, add COSHH to the British references: HSE explicitly distinguishes PPE for substances hazardous to health from PPE governed by PPER alone. The 2022 amendment extended duties to additional workers; it did not make all PPE risks fall under PPER. |
| AI wording | Use “possible PPE issue — reporter review required,” not “PPE non-compliance detected.” Seeing an item does not establish that it is appropriate for the task, fitted correctly or chemically suitable. The app should retain the task/area requirement and the reporter's decision. |
| Open panels/guards | Distinguish mechanical guarding from electrical enclosures. 1910.212 concerns machine hazards; 1910.303(g)(2) concerns guarding electrical live parts within its scope. An open cover in a photo does not establish that a circuit is energised. |
| Corrosion | 1910.22 is specifically relevant to walking-working surfaces. Do not imply it is a general pressure-vessel integrity standard. The existing “where pressure systems are affected” qualification is useful; engineering inspection must establish actual integrity. |
| Steam, heat and “other” | Remove the blanket “No specific general-industry standard” statement. Say “Check applicable specific standards; the General Duty Clause may be relevant to a recognised serious hazard where no specific OSHA standard applies.” It is not a universal citation for every miscellaneous condition. |
| Photo limits | “Excessive noise,” caustic identity, airborne exposure, electrical energisation and confined-space entry conditions require contextual or measured evidence. Keep them reportable by people without suggesting the image proves them. OSHA 1910.146 distinguishes a confined space from a permit-required confined space. |
| Hi-vis | Retain “not part of SHMS's current AI scope.” Treat the coverall rationale as the author's site-specific requirement, not a universal rule that coveralls remove any need for high-visibility clothing. PPE selection depends on the hazard assessment. |

## Risk scoring

The official ADPHC guideline was read at sections 5.3–5.3.3 and Tables 1–3. It uses consequence × likelihood, each 1–5. Table 1 runs from minor first-aid consequences to multiple fatalities. Table 2 runs from Rare to Frequent; Table 3 presents the 25 products and risk bands. The existing project transcription is substantively consistent with those tables. The PDF's printed band ranges have gaps for impossible integer products; keep its labels separate from implementation interval endpoints.

Section 5.3 considers existing controls, experience, relevant records and expert judgement. It does **not** prescribe the project's 0/1/2/3–5/6+ report-count thresholds. Recommendation: require an assessed likelihood and rationale; show repeated reports as supporting context. Reassess both consequence and likelihood after controls. Keep the hotspot density as a separate prioritisation display, not an injury probability. The guideline is non-mandatory guidance within the wider framework; the app's deadlines remain project choices.

## Direct sources checked

These URLs are evidence pointers rather than an exhaustive bibliography. Access date: 3 December 2026.

- ADPHC, Process of Risk Management, v4.0, 15 July 2024, especially pp. 7, 9–10: https://www.adphc.gov.ae/-/media/Project/ADPHC/ADPHC/PDF/OSHAD-SF/Technical-Guidelines/Process-of-Risk-Management--Eng.pdf
- ADPHC technical-guideline status: https://www.adphc.gov.ae/en/Legislation/Technical-Guidelines
- ADPHC Management System Elements, Element 1 §3.2, Abu Dhabi jurisdiction: https://www.adphc.gov.ae/-/media/Project/ADPHC/ADPHC/PDF/OSHAD-SF/Elements/Elements-Eng.pdf
- ISO's official standard/version page: https://www.iso.org/standard/45001
- OSHA General Duty Clause: https://www.osha.gov/laws-regs/oshact/section5-duties
- OSHA interpretation explaining its limited applicability: https://www.osha.gov/laws-regs/standardinterpretations/2003-12-18-1
- OSHA PPE assessment: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.132
- OSHA eye/face protection: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.133
- OSHA hand-protection selection: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.138
- OSHA walking-working surfaces: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.22
- OSHA machine guarding: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.212
- OSHA electrical equipment, including §(g)(2): https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.303
- OSHA holes and fall protection: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.28
- OSHA covers: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.29
- OSHA confined-space definitions: https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.146
- HSE L25, fourth edition (2022): https://www.hse.gov.uk/pubns/books/l25.htm
- HSE PPE scope and exclusions: https://www.hse.gov.uk/ppe/ppe-regulations-2022.htm
- HSE COSHH assessment: https://www.hse.gov.uk/coshh/basics/assessment.htm
- HSE PUWER overview: https://www.hse.gov.uk/work-equipment-machinery/puwer-overview.htm
- HSE workplace regulations L24: https://www.hse.gov.uk/pubns/books/l24.htm
- HSE pressure equipment and steam hazards: https://www.hse.gov.uk/pressure-systems/about.htm

## Suggested report wording

“SHMS categories were selected for the prototype and then cross-referenced to relevant OSHA and HSE guidance and selected ISO 45001 management-system topics. The app supports reporting, assessment and corrective-action records; the mapping does not establish regulatory compliance. The Abu Dhabi risk matrix is implemented as a decision aid, with assessment inputs confirmed by the user.”
