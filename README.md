# FHIRForge

**A local, synthetic-data healthcare interoperability portfolio MVP.**

Admission, order, and lab systems often send HL7 v2 messages, while downstream applications expect FHIR resources. An interface operator needs to trace a result from the original message to its acknowledgement, transformed resource, and delivery outcome.

FHIRForge receives HL7 v2 over HTTP, file upload, and MLLP, transforms supported messages into FHIR R4 Bundles, and records processing and delivery outcomes in SQLite. Its React console exposes the source payload, ACK, parsed fields, Bundle, and delivery history across 12 responsive views.

![FHIRForge overview showing synthetic traffic, processing metrics, and recent messages](docs/screenshots/01-overview.png)

## Key features

- Original-mode HL7 acknowledgements, duplicate detection, and a persistent processing ledger.
- FHIR R4 collection export and optional transaction routing with per-entry response checks.
- Source-scoped patient identifiers, explicit global authority trust, and decimal-safe observation serialization.
- Delivery retries, restart recovery for pending jobs, manual retry for ambiguous interrupted sends, and a localhost demonstration receiver.
- Synthetic message generation, parsed HL7 inspection, FHIR JSON download, and a light and dark monitoring console.

## Supported workflows

| Message | Workflow | Result where data is present |
| --- | --- | --- |
| ADT^A01 | Admission | Patient, Encounter, Practitioner |
| ADT^A04 | Registration | Patient, Encounter, Practitioner |
| ADT^A08 | Demographic update | Patient, Encounter, Practitioner |
| ORM^O01 | Clinical order | Patient, ServiceRequest, optional Encounter and Practitioner |
| ORU^R01 | Clinical observations | Patient, Observation, DiagnosticReport, optional Encounter and Practitioner |

The app accepts a bounded HL7 v2.5/v2.5.1 subset. Each newly transformed message generates a FHIR R4 4.0.1 collection Bundle. An accepted duplicate reuses the original outcome and links to the original record. SQLite keeps original messages, processing history, and generated Bundles. See [supported profiles and mappings](docs/MAPPINGS.md) and [known limitations](docs/LIMITATIONS.md).

## Windows quick start

Install Python 3.12 with the Windows Python launcher, Node.js 22 or newer, and npm. From the repository root in PowerShell:

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

Open [the integration console](http://127.0.0.1:8000) or [Swagger UI](http://127.0.0.1:8000/docs). The MLLP listener starts on 127.0.0.1 port 2575. Optional configuration comes from the process environment or a local copy of [.env.example](.env.example).

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tools\mllp_send.py examples\ORU-R01.hl7 --fresh-control
```

Cross-platform setup uses the same commands with the platform's virtual-environment executable.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -m forge
```

## Architecture

```mermaid
flowchart LR
    Source[Synthetic HL7 source]
    Console[React console]
    Source -->|ER7 over TCP| MLLP[MLLP listener]
    Source -->|POST| API[FastAPI]
    Console <-->|JSON, text, file| API
    MLLP --> Engine[ER7 parser and validation]
    API --> Engine
    Engine --> Mapping[R4 transformation and validation]
    Engine --> Ledger[(SQLite processing ledger)]
    Mapping --> Ledger
    Ledger --> Router[HTTP router]
    Router --> Demo[Local demonstration destination]
    Router --> External[Explicitly allowed HTTPS endpoint]
    Router --> Ledger
    MLLP -->|ACK| Source
```

Backend modules use FastAPI, Pydantic 2, a focused ER7 parser, Fhircraft R4 models, SQLite, HTTPX and Uvicorn. The browser uses React, TypeScript, Vite, Lucide and regular CSS. Direct dependency versions are pinned in [requirements.txt](requirements.txt) and [package.json](frontend/package.json). npm also uses a lockfile.

The dashboard derives its counts from SQLite. Transformed and delivered are separate measures and can count the same record. Pending counts transformed records with zero delivery attempts or a delivery currently sending. Processing duration covers parsing and transformation before outbound routing. Delivery failures count failed destination/message pairs.

Destinations use collection delivery by default. Transaction delivery is tested with a controlled HTTP fixture. It requires a FHIR base URL that supports transaction and update-as-create using client-assigned IDs. PUT replaces full resources. The engine checks the response Bundle type, entry count, and each entry status, and preserves collection export. [API reference](docs/API.md)

Patient identifiers are source-local by default. Cross-source matching requires an exact, explicitly trusted assigning authority in `FORGE_TRUSTED_PATIENT_SYSTEMS`. Historic Bundles retain their original IDs. [Identity policy and migration](docs/MAPPINGS.md#patient-assigning-authority)

## Demonstration and API

Start the app, enable **Local demonstration** in **Routing and Destinations**, then generate and submit a synthetic ORU from **HL7 Message Sender**. Open the message to inspect its ACK, parsed OBX, and FHIR Observation. Replay the same payload to observe duplicate handling, or enable the synthetic HTTP 503 endpoint to see retry and failure handling.

- [Guided demo](docs/DEMO.md)
- [API reference](docs/API.md)
- [Postman collection](docs/FHIRForge.postman_collection.json)
- [Synthetic HL7 fixtures and example FHIR Bundle](examples/)
- [Development status](DEVELOPMENT_STATUS.md)
- [Final technical audit](AUDIT_REPORT.md)
- [Release candidate defect resolution](DEFECT_RESOLUTION_REPORT.md)
- [Reproduce browser, validator, and performance checks](docs/QA.md)
- [Changelog](CHANGELOG.md)

## Console screenshots

All captures came from the running app using synthetic fixtures and a temporary SQLite ledger.

![FHIR transformation workbench showing the collection Bundle for an MLLP observation](docs/screenshots/05-fhir-transformation-workbench.png)

| Workflow | Screenshots |
| --- | --- |
| Intake and monitoring | [Overview](docs/screenshots/01-overview.png) · [HL7 sender](docs/screenshots/02-hl7-message-sender.png) · [Message explorer](docs/screenshots/03-message-explorer.png) |
| Parsing and transformation | [HL7 parser](docs/screenshots/04-hl7-parser.png) · [FHIR workbench](docs/screenshots/05-fhir-transformation-workbench.png) · [FHIR resource explorer](docs/screenshots/06-fhir-resource-explorer.png) |
| Routing and validation | [Routing and destinations](docs/screenshots/07-routing-and-destinations.png) · [Validation centre](docs/screenshots/08-validation-centre.png) · [Failed message queue](docs/screenshots/09-failed-message-queue.png) |
| Layouts | [Dark theme](docs/screenshots/10-dark-theme.png) · [Mobile](docs/screenshots/11-mobile-responsive.png) |

## Verification and benchmark

The approved application revision passed **106 automated tests** and the production frontend build. HL7 Validator CLI 7.0.9 reported **zero base FHIR R4 errors across six representative Bundles** and **27 warnings**. The warnings cover 23 narrative recommendations, two performer recommendations for a fixture without a source observer, and two UCUM checks unavailable with terminology services disabled. [Test report](TEST_REPORT.md) · [Reproduction commands](docs/QA.md)

The isolated Windows benchmark transformed **1,600 synthetic messages** over local HTTP. The 1,000-message batch reached **18.44 messages/s** at **64.79 ms p95 HTTP latency**. It measured sequential intake, transformation, and SQLite persistence with routing disabled. [Performance report](PERFORMANCE_REPORT.md)

## Security and scope

Use synthetic data exclusively. The single-process engine binds to loopback by default, and external delivery is off unless explicitly configured. The ledger stores source payloads locally and sender identity is unauthenticated. Verification covers base R4 and transaction delivery to a controlled HTTP fixture. Terminology conformance, implementation-guide conformance, and full receiving-server interoperability remain outside scope. [Security review](SECURITY_REVIEW.md) · [Known limitations](docs/LIMITATIONS.md)

## License

[MIT](LICENSE)
