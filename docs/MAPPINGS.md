# HL7-to-FHIR mappings

## Accepted ER7 subset

- HL7 v2.5 and v2.5.1 by MSH-12.1, with optional VID components, one PID, and at most one PV1. ADT requires EVN and PV1. ORU groups OBX beneath the preceding OBR and requires at least one OBX per OBR.
- Original-mode ACK requires empty MSH-15 and MSH-16. Supply MSH-3 and a 1–20 character MSH-10. MSH-11 supports P, T and D with processing mode absent. MSH-9.3 may be omitted or match ADT_A01 for supported ADT triggers, ORM_O01 for ORM or ORU_R01 for ORU.
- ORM supports one or more adjacent ORC (NW) and OBR new diagnostic-order pairs after patient context. Optional NTE segments may follow a complete pair. OBR-4 and a placer or filler ID are required, with matching values wherever both ORC and OBR supply the same ID type. Incomplete, orphaned, and other order groups reject the whole message.
- CR, LF and CRLF segment separators are accepted. MSH-1/2 declare delimiters. The parser shows fields, repetitions, components and subcomponents, including untransformed segments. Five standard delimiter escapes are decoded.
- MSH-3/4/10 identify a submission. MSH-7, MSH-9, MSH-11 and MSH-12 are checked. Identical retransmissions keep the original outcome and changed content under the same key is rejected.
- PID-3 and PID-5 are required. PV1-2 is required when PV1 exists. The parser and validator enforce this subset of the [HL7 v2.5.1 structures](https://hl7.eu/HL7v2x/v251/hl7v251msgstruct.htm).

| Source field | FHIR target | Rule |
| --- | --- | --- |
| PID-3 | Patient.identifier | Repeated CX. ISO and UUID authorities become URNs and explicit URI authorities retain their URI. Namespace-only authorities use a local URN. |
| PID-5 | Patient.name | Repeated XPN family and given names. |
| PID-7 | Patient.birthDate | Complete calendar date. |
| PID-8 | Patient.gender | M/F/O/U map to male/female/other/unknown. A maps to other, N maps to unknown. Unrecognized values are omitted. |
| NK1-2 | Patient.contact.name | Contact name only. |
| PV1-2 | Encounter.class | I/O/E/P map to IMP/AMB/EMER/PRENC. Other supplied values retain the v2 code system. |
| PV1-7, OBR-16, ORC-12, OBX-16 | Practitioner and references | XCN identifiers and names. PV1 attaches an Encounter participant, ORM attaches a requester, and an identified responsible observer becomes an Observation performer. |
| PV1-19, 44, 45 | Encounter.identifier and period | Visit identifier and admission/discharge time. Discharge implies finished. Admission time or A01 implies in-progress. Otherwise status is unknown. |
| ORC-1/5 | ServiceRequest.status and intent | Selected order statuses map to R4. A new order defaults to active when status is absent or unmapped. Intent is order. |
| OBR-2/3 or ORC-2/3 | ServiceRequest.identifier | Placer and filler identifiers when present. |
| ORC-9 | ServiceRequest.authoredOn | HL7 order transaction time. |
| OBR-4 | ServiceRequest.code or DiagnosticReport.code | Source identifier, display, and coding system. |
| OBR-7/25 | DiagnosticReport.effectiveDateTime and status | Observation time and mapped result status. Unmapped status becomes unknown. |
| OBX-2/5 | Observation.value[x] | NM to Quantity, ST/TX/FT to string, CE/CWE to CodeableConcept. Unsupported nonempty datatypes raise a validation error. |
| OBX-3/6 | Observation.code and Quantity.unit | LN and explicit UCUM retain their standard URIs. Units without explicit UCUM remain display text. |
| OBX-11/14 | Observation.status and effectiveDateTime | Selected HL7 result statuses and observation time. Unknown status is rejected. |
| ORU OBR/OBX grouping | DiagnosticReport.result | References only to observations in the report's own group. |

Code-system designators LN, SCT, UCUM and ICD10 map to canonical identifiers. Other labels use local URNs. Existing URI strings pass through. The app does not infer clinical codes or units. Complete mapped datetimes with clock components require an explicit UTC offset. The app accepts date-only values and pads missing seconds for minute-precision values.

Each resource has a UUID and an in-Bundle urn:uuid reference. Patient UUIDs derive from the first PID-3 repetition's value and its identifier system. Other resource UUIDs are event-scoped. Fhircraft 0.10.0 validates the R4 collection and its resources. The application checks references against the Bundle fullUrls. [FHIR R4 Bundle specification](https://www.hl7.org/fhir/R4/bundle.html)

### Patient assigning authority

- The default is source-local for missing, namespace-only, or untrusted qualified authorities. The local system URN hashes a structured key containing both sender HDs and the namespace and normalized authority. Sender HDs require usable MSH-3 and MSH-4 values. Partial universal pairs, repeats and extra components are rejected. Namespace case is preserved and surrounding spaces and trailing empty components are normalized.
- Set `FORGE_TRUSTED_PATIENT_SYSTEMS` to a comma-separated list of exact canonical identifiers for authority systems that are verified to be shared by the configured synthetic sources. Examples include `urn:oid:1.2.3.4.5`, a lowercase canonical `urn:uuid:...`, or an agreed named HTTP(S) authority. By default the list is empty. A syntactically valid OID, UUID or URI grants no trust by itself.
- HTTP(S) authority normalization lowercases the host, removes the DNS root dot and default port, and preserves the path. Only exact configured systems can qualify for sharing. IP literals, single-label names, local-use suffixes, and URLs with a query or fragment are ineligible for global trust. Other valid URNs remain local. No DNS or network request participates in identity classification.
- Global sharing deliberately ignores source scope for the same trusted system and identifier value. Configure only systems with an explicit shared identity agreement. Sender identity is supplied by the message and is unauthenticated in this synthetic demo. Trust changes can change future Patient IDs.
