# Release checklist

## Release candidate gates

- [x] Capture a pre-change source archive and run the baseline defect regressions.
- [x] Fix local identity collisions, header and ACK handling, numeric fidelity, and incomplete order groups.
- [x] Run independent base R4 validation on the six freshly generated Bundles.
- [x] Inspect the full staged file list, synthetic fixtures, license and lockfile. Exclude local ledgers, generated build output and virtual environments.
- [x] Verify fresh dependency setup, frontend build, and 77 passing tests in a separate clean checkout.
- [x] Verify all 12 views at three viewport widths, including decimal-scale preservation in the download.
- [x] Run the 1,600-message benchmark and record the comparison with previous runs.
- [ ] Obtain explicit owner approval for any GitHub push.

## Local portfolio release

- [x] Preserve a pre-change source archive outside Git.
- [x] Keep original collection export, the existing console, and localhost launch defaults.
- [x] Exercise HTTP and MLLP ingestion and the real local delivery endpoint.
- [x] Validate transaction request and response handling against a controlled HTTP fixture.
- [x] Run the independent base R4 validator against five collections and one transaction.
- [x] Run regression tests, frontend build, browser audit, and dependency audits.
- [x] Measure startup, idle resources, and 100, 500, and 1,000 message batches on the audit workstation.
- [x] Review README, Windows setup and launch scripts, Mermaid diagram, environment example, mapping and API docs, Postman collection, demonstration instructions, synthetic examples, changelog and MIT license.
- [x] Verify ignore coverage for environment configuration, virtual environments, SQLite files, dependency directories and frontend build output.
- [x] Review source for credentials and inspect synthetic examples.
- [ ] Qualify against a full independent FHIR transaction server before claiming interoperability with external servers.
- [ ] Validate against the intended implementation guide and terminology service before claiming profile or terminology conformance.
- [ ] Obtain owner approval before publishing to GitHub.

The repository remains local. Portfolio readiness is limited to the documented synthetic-data and single-process deployment scope.
