# Reproduce release checks

Run the setup script from the repository root. For the optional tooling, install the pinned QA dependencies into the same virtual environment.

```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe -m pip install -r requirements-qa.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tools\browser_smoke.py
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt -r requirements-qa.txt
npm.cmd --prefix frontend audit
.\.venv\Scripts\python.exe tools\benchmark.py
```

The browser harness opens a temporary ledger and checks all 12 views at desktop, tablet, and mobile widths. Pass `--browser-executable` to use an installed Chrome or Chromium. The benchmark sends 1,600 unique synthetic ORU messages in sequential 100, 500, and 1,000 message batches, with destinations disabled.

## Independent base R4 validation

Use Java 21 and the validator_cli.jar asset from [HL7 Validator CLI 7.0.9](https://github.com/hapifhir/org.hl7.fhir.core/releases/tag/7.0.9). Put the jar outside the checkout and set the path below. The first validator run may download the R4 packages.

```powershell
$validatorJar = 'C:\path\to\validator_cli.jar'
$fixtureOutput = Join-Path $env:TEMP ('fhirforge-validator-' + [guid]::NewGuid())
.\.venv\Scripts\python.exe tools\validate_examples.py $fixtureOutput
$bundles = @(Get-ChildItem $fixtureOutput -Filter '*.json' | Select-Object -ExpandProperty FullName)
java.exe -Xmx768m -jar $validatorJar $bundles -version 4.0.1 -tx n/a
```

The exporter generates five collection Bundles and one ORU transaction Bundle from the versioned synthetic inputs. This run checks base R4. Terminology checking, implementation-guide conformance, and interoperability with a full receiving server are separate checks.
