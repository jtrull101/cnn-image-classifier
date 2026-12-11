# Security scanning

Goal: secrets, vulnerable dependencies and insecure code fail the build.

- [x] `make security` runs gitleaks (history), pip-audit (locked dependencies, with hashes) and
  semgrep (`p/python`, `p/security-audit`); `make check` includes it.
- [x] CI job "Security Scan" runs it on every push and PR.
- [x] Fix the first findings: the dataset cache no longer uses `pickle` (numpy files, no pickle
  loading), and the unused `empty_state.html` template is deleted.
- [ ] Make "Security Scan" a required check (shared setting; needs the owner's approval).

Decisions:

- pip-audit and semgrep run as isolated pinned tools (`uvx --from`), because semgrep's own pins
  pull a vulnerable `wcmatch` into the project lock.
- gitleaks is installed in CI from a pinned release verified by its published SHA-256.
- Old `.pkl` caches are ignored and rebuilt as `.npy`.
