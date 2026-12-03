# 9. Confine dataset paths and downloads

Status: accepted

## Context

Training routes read any directory the process could, and URL downloads fetched any URL,
including loopback, private and cloud metadata addresses.

## Decision

Client paths and names are resolved and must lie inside the datasets directory. Downloads use
HTTPS only, require public addresses on every redirect hop, connect to the checked address while
verifying TLS against the host name, and are bounded in size and time. Environment proxies are
not used.

## Consequences

- Breaking: datasets elsewhere on disk must be moved into the datasets directory.
- Breaking: `http` downloads and downloads from internal hosts stop working.
- Hosts that need an outbound proxy cannot download datasets.
- There is no host allowlist, and extracted archive size is unlimited.
