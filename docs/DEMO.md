# Demonstration guide

1. Start FHIRForge with the Windows quick-start scripts.
2. In Routing and Destinations, enable **Local demonstration**.
3. In HL7 Message Sender, select **ORU^R01**, generate a sample, and submit. The workbench displays FHIR JSON with a Patient, Encounter, Practitioner, Observation and DiagnosticReport.
4. In the message detail, inspect **Parsed structure**, **ACK**, and **Delivery**. The local destination should report HTTP 200. Its receipt also appears in Routing and Destinations.
5. Submit the same message again to record an accepted duplicate and follow the link to its original outcome. Edit the result without changing MSH-10 to record a control-ID conflict.
6. Generate an invalid sample and submit. The validation view should report the missing PID-3. Correct the field and supply a fresh MSH-10 before resubmitting.
7. Add and enable the local HTTP 503 endpoint, then submit a fresh sample. The Failed Message Queue shows the record. Open its Delivery tab and retry. The 503 target records two more attempts and the successful local destination stays at one attempt.
8. Send a fresh sample through the TCP listener.

```powershell
.\.venv\Scripts\python.exe tools\mllp_send.py examples\ORU-R01.hl7 --fresh-control
```

9. Find the new record in Message Explorer with transport MLLP. Review the Dashboard and Audit Logs to see the corresponding activity.

For a precision check, generate an ORU and change its numeric result from 13.4 to 13.400 before submitting. The downloaded FHIR JSON retains 13.400 as a number. The local demo receiver accepts collection delivery. The optional transaction mode requires a compatible separate recipient and was verified with a controlled HTTP fixture.

For raw HTTP file submission, run:

```powershell
curl.exe -H "Content-Type: application/octet-stream" --data-binary "@examples/ADT-A01.hl7" http://127.0.0.1:8000/api/messages
```
