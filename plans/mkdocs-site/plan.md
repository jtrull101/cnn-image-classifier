# Documentation site

Goal: the docs build as a MkDocs Material site, and broken links fail the build.

- [x] `mkdocs.yml`, `docs/index.md`, nav with every page and ADR (a test keeps it complete).
- [x] `make docs` (strict) and `make docs-serve`; CI job "Documentation".
- [x] Fix broken links the strict build found (`docs/DATASETS.md`, README).
- [ ] Decide on migrating off Material for MkDocs before its end of life on 2027-05-05.
