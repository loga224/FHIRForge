# Test report

## Final authority and browser checks

- The complete development suite passed **106 tests** at application-code revision `bec0dbb`, including the original 77 cases. A fresh checkout also completed the Windows setup and production build during this corrective cycle.

- The baseline localhost cross-facility test reproduced the shared Patient resource ID. The corrected case checks both the logical ID and the transaction PUT target.
- Independent HTTP probes checked 13 default-local authority pairs, explicit trust, malformed authorities, sender ambiguity, restart normalization, the original ACK repros, exact numeric tokens, and complete ORM order groups.
- The checked-in Chrome harness passed without overrides at 1280, 820 and 390 px across all 12 views. It opened the Observation row, copied its Bundle and verified the downloaded 13.400 value.
- Official HL7 Validator CLI 7.0.9 checked six synthetic Bundles exported through application execution. It reported zero base R4 errors, 23 narrative recommendations, two performer recommendations on the observer-free fixture and two UCUM checks unavailable in offline terminology mode.
- pip check found no dependency inconsistencies. pip-audit and npm audit reported no known vulnerabilities.

## Release candidate

- Baseline defect regression run recorded 22 failures and 16 passing cases before implementation changes.
- The first corrected full run passed 74 tests. The final clean checkout passed **77 tests**, including an oversized malformed OID, persistence, wire-scale checks, performer mapping, and startup recovery. The final application-code revision tested in the checkout was `1ee7144`. The fresh setup script installed the pinned direct dependencies, performed npm clean install, and built the production frontend.
- The checked-in Chrome smoke script passed all 12 views at 1280, 820 and 390 px. It submitted a synthetic result of 13.400 and checked that the downloaded Bundle retained its decimal scale.
- TypeScript and Vite completed. npm audit reported zero vulnerabilities. pip-audit reported no known vulnerabilities for the runtime and pinned QA dependency files.
- Official HL7 Validator CLI 7.0.9 reran on six freshly exported synthetic Bundles and returned zero errors and 27 warnings. These comprised 23 missing narratives, two missing performers, and two UCUM checks unavailable with terminology disabled. [Reproduction commands](docs/QA.md)

## Historical audit checks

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
