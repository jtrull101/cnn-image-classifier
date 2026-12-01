# 3. Require Python 3.11.5 or later

## Context

`soupsieve` 4.0 fixes an open security alert and needs Python 3.11.5 or later. While the project
also supported 3.11.0 to 3.11.4, uv locked those releases to `beautifulsoup4` 4.6.3, a much older
version, so the lockfile held two of them.

## Decision

Every workspace package declares `requires-python = ">=3.11.5,<3.14"`.

## Consequences

- The lockfile holds one `beautifulsoup4` and the patched `soupsieve`.
- Python 3.11.0 to 3.11.4 are no longer supported. CI and the Docker image use newer releases.
