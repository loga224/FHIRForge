# FHIRForge

**Transforming Healthcare Messages into Interoperable Data.**

FHIRForge is a local healthcare integration engine for demonstrating how an HL7 v2 feed becomes structured FHIR R4 data. It receives ER7 messages over HTTP and MLLP, records processing outcomes in SQLite, and exposes the source payload, ACK, parsed fields, Bundle, and delivery history in a React console.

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

- [Guided demo](docs/DEMO.md)
- [API reference](docs/API.md)
- [Postman collection](docs/FHIRForge.postman_collection.json)
- [Synthetic HL7 fixtures and example FHIR Bundle](examples/)
- [Development status](DEVELOPMENT_STATUS.md)
- [Final technical audit](AUDIT_REPORT.md)
- [Release candidate defect resolution](DEFECT_RESOLUTION_REPORT.md)
- [Reproduce browser, validator, and performance checks](docs/QA.md)
- [Changelog](CHANGELOG.md)
- [MIT license](LICENSE)

Use synthetic data exclusively. Run the single-process engine on loopback. External delivery is off by default. Review the [security and operational limits](docs/LIMITATIONS.md) before changing configuration.
