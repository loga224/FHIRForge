# Security review

## Final identity trust policy

The trust list defaults to empty. The router's destination allowlist and the mapper's Patient trust list configure separate operations. The mapper performs no DNS or network lookup. It canonicalizes supported authority syntax, requires exact opt-in for global identity, and excludes IP literals, single-label hosts and known local-use suffixes from HTTP(S) global trust. Structured local keys include application, facility and authority. Malformed authorities and unusable sender HDs are rejected.

Sender identity remains unauthenticated. Operators must verify a shared namespace before enabling it and account for historic Bundle IDs before destination replay. [Patient authority policy](docs/MAPPINGS.md#patient-assigning-authority)

## Release candidate changes

- Local Patient identifier systems include sender application and facility. Unscopable identities and malformed universal assigning authorities are rejected before any route is attempted. Existing Bundles require operator review before replay into a shared transaction destination.
- Unsupported acknowledgment modes receive an explicit responder rejection. Numeric fields remain JSON numbers and are checked before persistence. The browser displays server-provided JSON as text.
- Opt-in transaction configuration describes the receiving-server requirements and the effect of PUT. Startup recovery sends only queued jobs for destinations that remain enabled. Interrupted in-flight attempts are flagged for manual review.
- The release-stage source list includes documentation, the license, the npm lockfile, and synthetic fixtures. The targeted staged secret scan found no matches for the searched key formats. Local runtime artifacts are excluded.

## Scope and findings

| Severity | Finding | Resolution or residual exposure |
| --- | --- | --- |
| High | An administrator-allowlisted hostname could resolve to a private or loopback address. The baseline client performed its own DNS lookup at connection time. | Check every returned address for public unicast and connect to one checked IP. Preserve the original Host header, TLS SNI, and certificate verification. The two built-in loopback endpoints remain explicit exceptions. |
| Medium | Transaction response bodies add a potential memory and time exposure. | Cap the raw response at 2 MiB, request identity transfer encoding, and apply a three-second wall-clock limit to each attempt. |
| Medium | Active MLLP clients could outlive listener shutdown. | Track connection tasks, cancel them on shutdown, and close their sockets. Partial frames also have a 30-second production read timeout. |
| Medium | Host-local processes have unconstrained access to the loopback API and ledger. | Accepted portfolio limitation. Authentication, authorization, encryption at rest, retention policy, and production network security require a separate deployment design. |

## Existing controls reviewed

- External routing is disabled by default. Enabling it requires an exact administrator-managed HTTPS URL allowlist. Redirect following, ambient proxies, and cross-destination connection reuse are disabled. Review tests include a real local HTTP redirect and private-address rejection. The positive pinned-address test uses a controlled DNS answer and inspects the HTTP and TLS identities. A public TLS recipient was outside this audit.
- The normal HTTP and MLLP launch paths bind to loopback. The browser API has Host and write-Origin checks, and the permitted development CORS origins are explicit. These checks do not provide authentication.
- SQL values are bound parameters. React renders message-derived strings as text. Uploads are consumed as bytes without persisting a filename. Samples are selected from an enum, and the frontend assets use Starlette static serving rooted in the built assets folder.
- HTTP uploads and MLLP payloads are bounded at 256 KiB. Destination settings are limited to 4 KiB, and local receipt payloads are bounded at 2 MiB. Rate limiting and automatic data purging are outside the local-demo scope.
- Runtime HTTP access logs are disabled by the launcher and HTTPX request logging stays at warning level. Audit records store event descriptions and destination IDs. SQLite deliberately retains original message content and generated resources for inspection.
- A targeted source scan found no matches for private-key headers or common GitHub, AWS access-key, and API secret formats. Example records were reviewed as synthetic fixtures. The scan and dependency audits are point-in-time checks.
- Python and npm dependency audits reported no known vulnerabilities for the declared environment. External publication was excluded.

[Scope and operational limitations](docs/LIMITATIONS.md)
