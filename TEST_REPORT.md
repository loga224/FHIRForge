# Test report

**Audit date** 2026-12-04

| Check | Result | Evidence |
| --- | --- | --- |
| Python regression suite | 36 passed | Run `python -m pytest -q`. The suite covers both HL7 versions and all five message types, segmentation, escapes, ACK codes and correlation, conflicts, scoped identity, FHIR validation and response handling, persistence, and metrics. |
| Real TCP MLLP | Passed | Fragmented input, persistent connections, malformed framing, oversize input, six concurrent clients, partial-frame timeout, ACK before routing, and shutdown. The timeout test uses 0.8 seconds, while the production timeout is 30 seconds. |
| Real local HTTP delivery | Passed | Loopback collection receipt, HTTP status handling for 400, 401, 403, 429, 500 and 503, connection refusal, timeout, redirect suppression, retry exhaustion and manual retry. The wire test uses a controlled recipient and substitutes address resolution so it can exercise HTTP locally. |
| FHIR transaction delivery | Passed in HTTP fixture | PUT target URLs match resource IDs, internal references remain resolvable, collection export stays intact, and an HTTP 200 with a failed entry is recorded as a failure. A full FHIR server was outside the executed test setup. |
| Independent HL7 FHIR Validator CLI 7.0.9 | Six inputs, zero errors, 27 warnings | Executed with `-version 4.0.1 -tx n/a` on the five freshly generated collection Bundles plus an ORU transaction Bundle. The three ADTs had 3 warnings each, ORM had 4, and each ORU form had 7. Warnings concerned narrative recommendations, an Observation performer recommendation, and a UCUM check unavailable without a terminology service. |
| Production frontend build | Passed | `npm --prefix frontend run build` executes TypeScript `--noEmit` and Vite. |
| Windows setup script | Passed | Dependency installation checks, npm clean install, and production build finished on the audit workstation. npm reported an esbuild install-script advisory while the build completed successfully. |
| Chrome browser audit | Passed | Checked navigation and document width for all 12 views at 1280, 820 and 390 px. Exercised local delivery, duplicate and invalid states, clipboard content, downloaded JSON, filtering, upload, clear, dark mode, and sidebar toggle. Other action handlers were reviewed in source. |
| Python and npm dependency audits | Passed | `pip-audit -r requirements.txt` found no known vulnerabilities. `npm --prefix frontend audit` reported zero. |

The prior test-client warning is resolved by the pinned test-client dependency. Fhircraft and local reference checks run in the application. The independent validator verifies the base specification for these fixtures. Terminology validation and profile conformance require separate validation.

Validator log and generated inputs are retained in the local `%TEMP%\FHIRForge-audit-69c4fc46` evidence directory. [Regression suite](tests/test_audit.py) · [Baseline suite](tests/test_engine.py)
