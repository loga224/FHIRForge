# FHIRForge final technical audit

## Final authority and browser follow-up

The prior release verification reproduced a residual collision for a localhost assigning authority. The corrected candidate defaults accepted authorities to sender-local systems and permits shared identity only for explicitly trusted, eligible systems. Direct HTTP probes exercised 13 authority pairs and verified distinct transaction targets, trusted OID behavior, restart consistency, correlated ACKs, numeric fidelity and order integrity. The dependency and browser checks ran on a separate checkout.

Validator CLI 7.0.9 checked five collections generated through the HTTP ingestion handler and an ORU transaction derived from the stored Bundle. It reported zero base R4 errors and 27 warnings. [Defect resolution](DEFECT_RESOLUTION_REPORT.md) · [Test evidence](TEST_REPORT.md)

## Release candidate follow-up

**Verdict · RELEASE CANDIDATE READY** for the documented local, synthetic-data profile.

The initial independent review reproduced four release blockers. The release candidate adds sender-scoped local Patient identity, original-mode header rejection, decimal-safe serialization with explicit precision limits, and complete validation of supported ORM order pairs. It stages outbound jobs in the intake transaction and resumes unattempted, enabled jobs after restart. In-flight interruptions require operator review.

The clean checkout passed 77 tests and the Windows setup and production build. The current base R4 validator rerun reports zero errors for the six representative Bundles. Full FHIR server interoperability, clinical correction reconciliation, terminology validation, and implementation-guide conformance remain outside the verified release scope. [Defect resolution](DEFECT_RESOLUTION_REPORT.md) · [Current test evidence](TEST_REPORT.md)

## Historical audit

**Verdict: CONDITIONAL PASS** for the local synthetic-data portfolio release.

The engine passed the supported HL7 workflows through its real HTTP and TCP interfaces, and the local delivery lifecycle behaved as documented. The independent HL7 validator found zero base R4 errors across six generated Bundles. Transaction compatibility with a full independent FHIR server, terminology validation, and implementation-guide conformance remain open. Docker and Maven were unavailable on the audit workstation. The transaction wire test used an isolated loopback HTTP fixture.

## Findings

| Severity | Baseline defect or gap | Outcome |
| --- | --- | --- |
| High | An approved hostname could route to a private address after DNS resolution. | Public-unicast checks and IP pinning now preserve the approved HTTPS identity. |
| High | Related events gave the same patient a different logical ID each time. | Newly processed messages derive the Patient ID from the primary PID-3 identifier and assigning authority, with a sending-source fallback. Bundle IDs now keep delivery idempotency keys unique across events. |
| Medium | Malformed or unsupported messages could use AE instead of AR and lose MSH-10 correlation even when the header was readable. ACK processing IDs were hardcoded. | Rejections now use AR and preserve readable header information. ACKs reuse the originating processing ID. |
| Medium | Outbound routing could delay an MLLP ACK and live sockets were left active during shutdown. | The listener now sends the ACK after committing the message and before routing. Connection tasks close on shutdown. |
| Medium | A very large valid-looking OBX numeric string could exceed the finite numeric range. Escaped subcomponent delimiters could be split after decoding. | Out-of-range values fail cleanly, and names and assigning authority components split before decoding. |
| Medium | Collection POSTs could not request FHIR transactions. Outbound attempts lacked a wall-clock bound, and an interrupted multi-destination route could leave untouched destinations stuck in sending state. | Optional transaction delivery uses stable PUT targets and validates response entry status and count. Each claim is acquired at the point of dispatch. Attempts have a total timeout. |
| Low | Starlette's fallback TestClient transport emitted a deprecation warning. | Pinned the supported HTTPX2 test-client dependency and reran the suite. |

No critical defect was found in the verified local workflows. Same-ID patient updates still depend on the configured recipient, and transaction PUT can replace a more complete server record. The engine keeps existing stored data unchanged and does not perform longitudinal merging or reconcile identity across unrelated assigning authorities.

## Measured performance

On the eight-logical-processor Windows workstation with 7,877 MiB usable RAM, startup took 14.55 seconds and idle working set was 1127.54 MiB. The 1,000-message batch sustained 14.62 messages per second with 82.62 ms p95 latency, 784.98 MiB sampled peak working set, and 84.04% CPU on a one-logical-core scale. The full run verified 1,600 transformations. [Performance report](PERFORMANCE_REPORT.md)

## Evidence and files

The pre-change source archive is `%TEMP%\FHIRForge-audit-69c4fc46\baseline.tar`. SHA-256 is `26C575EF6292B45CE18B95DD1949CB9381366627DA4B01867C52BBEAE26CA047`. The archive covers the Git-visible source and fixtures and excludes ignored runtime state.

- Engine and protocol changes in `forge/main.py`, `forge/hl7.py`, and `forge/transform.py`.
- Transaction configuration in `frontend/src/main.tsx`. The existing console layout and routes were preserved.
- Regressions in `tests/test_engine.py` and `tests/test_audit.py`. Optional performance harness in `tools/benchmark.py`.
- Updated `requirements.txt`, `README.md`, `CHANGELOG.md`, `DEVELOPMENT_STATUS.md`, the API and mapping guides, known limitations, and the example ORU Bundle.
- Audit deliverables include this report, the test report, security review, performance report, and release checklist.

The source and documentation are ready for local portfolio review. The repository has no configured remote, and no GitHub publication was performed.

[Test report](TEST_REPORT.md) · [Security review](SECURITY_REVIEW.md) · [Performance report](PERFORMANCE_REPORT.md) · [Release checklist](RELEASE_CHECKLIST.md)
