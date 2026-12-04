# API reference

Base URL is http://127.0.0.1:8000. Swagger is available at /docs.

| Method and path | Operation |
| --- | --- |
| POST /api/messages | Send UTF-8 text/plain or application/hl7-v2. Use application/octet-stream for file contents. |
| GET /api/messages | List by q, status, kind, limit and offset. Status queue includes validation and delivery failures. |
| GET /api/messages/{id} | Inspect payload, parsed data, Bundle, ACK, deliveries and audit history. |
| POST /api/messages/{id}/retry | Try failed and newly enabled destinations using the stored Bundle. |
| GET /api/stats | Receive current counts, message mix and average processing duration. |
| GET /api/resources | List resource IDs and originating message IDs. Filter by q and paginate with limit and offset. |
| GET /api/audit | Read the latest 200 recorded events. |
| GET, POST /api/destinations | List or create destinations. POST takes name, url, enabled, and optional mode (collection or transaction). |
| PATCH /api/destinations/{id} | Set enabled to true or false. |
| GET /api/settings | Retrieve size limits, supported message types, and listener settings. |
| GET /api/samples/{kind} | Get synthetic HL7 with a fresh control ID. Set invalid=true for a missing identifier. |
| POST /api/demo | Store a valid collection Bundle with a required Idempotency-Key header. |
| GET /api/demo | List local Bundle receipts. |
| POST /api/demo/failure | Return HTTP 503 for retry testing. |

HTTP intake returns a record with status transformed, failed, or duplicate. Inspect that status and the ACK to determine the clinical processing outcome. Oversized and unsupported HTTP requests return 413 and 415. A rejected retry of a record without a valid Bundle returns 409.

MLLP uses VT (0x0B), UTF-8 HL7, and FS CR (0x1C 0x0D). AA confirms successful local transformation and a committed SQLite record, or an accepted retransmission of an existing outcome. It may precede downstream delivery. AE indicates a clinical content or transformation error, including conflicting control IDs. AR indicates rejection at the framing, encoding, or supported header boundary, including enhanced negotiation. MSA-2 echoes a recoverable MSH-10. A rejected duplicate reuses the original rejection class.

Collection mode posts to a Bundle receiver. Fixture-tested transaction mode posts to the FHIR server base URL and sends one full replacement PUT per resource, using stable targets from the persisted Bundle. The receiver needs update-as-create, client-assigned IDs, and in-transaction reference resolution. Delivery requires HTTP success, a FHIR Bundle of type transaction-response, matching entry count, and a 200, 201, or 204 status for each entry. The collection export remains available as bundle_json in message responses. It preserves numeric tokens for inspection, copy, and download.

One transient retry may repeat a destination request after an ambiguous outcome. Each attempt reuses the same message delivery key. Pending jobs for enabled destinations resume on startup. A send interrupted in progress is marked failed and is eligible for manual retry.
