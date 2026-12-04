# FHIRForge v1.0.0 — HL7 v2 to FHIR Integration Engine

FHIRForge is a local integration engine and monitoring console for demonstrating healthcare interoperability with synthetic data.

## Included workflows

- Receive supported HL7 v2.5 and v2.5.1 messages through HTTP, file upload, and MLLP. Inspect original-mode ACKs and correlate them using the message control ID.
- Transform ADT, ORM, and ORU messages into FHIR R4 collection Bundles. Send optional transaction Bundles to a compatible recipient using stable PUT targets.
- Isolate local Patient identities by sending application and facility. Enable cross-source sharing only for explicitly trusted, eligible global assigning authorities.
- Preserve accepted clinical numeric values and decimal scale in persisted, routed, and downloaded FHIR JSON. Reject unsupported precision or range before delivery.
- Track validation, duplicates, routing, retries, and restart recovery in a 12-view responsive React console backed by SQLite.

## Verification

- 106 automated tests passed, including live HTTP and MLLP scenarios, identity isolation, persistence, and transaction delivery against a controlled HTTP fixture.
- The production frontend build and browser checks passed.
- HL7 Validator CLI 7.0.9 found zero base R4 errors across six representative Bundles and 27 documented warnings.
- The isolated sequential HTTP benchmark transformed 1,600 synthetic messages. The 1,000-message batch recorded 18.44 messages/s and 64.79 ms p95 latency with routing disabled.

## Scope

The engine runs locally and is intended for synthetic data. External delivery is disabled by default. Transaction mode requires a compatible FHIR R4 server that supports client-assigned IDs and update-as-create. PUT replaces the full resource. Full receiving-server interoperability, terminology and implementation-guide conformance, and authenticated sender identity remain outside the verified scope.

Use the README for installation and the synthetic demo. The repository includes the mapping guide, API reference, QA evidence, and MIT license.
