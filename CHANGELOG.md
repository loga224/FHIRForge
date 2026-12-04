# Changelog

## Unreleased

- Defaulted untrusted Patient assigning authorities to sender scope and added exact opt-in trust for eligible global systems.
- Scoped the browser smoke test to the intended Observation result.

- Scoped local Patient identity to the sending application and facility.
- Enforced the supported original-mode MSH and ACK profile and validated every ORM order group.
- Preserved supported OBX numeric values and decimal scale across storage, routing and export.
- Persisted pending deliveries with intake and resumed eligible pending work on startup.
- Added repeatable browser and official-validator fixture tooling.

- Added optional FHIR transaction delivery, transaction response checks, and scoped Patient identity for newly processed messages.
- Corrected malformed-message ACK correlation, DNS destination checks, bounded outbound response handling, and MLLP shutdown.
- Added wire-level regression tests and a synthetic performance benchmark.

## 0.1.0

Initial portfolio release with HL7 HTTP and MLLP ingestion, FHIR R4 collection Bundles, local routing, a SQLite audit ledger, and a React integration console.
