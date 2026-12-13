# Opt-in XLA with a user-fetched ptxas

## Goal

Keep the published GPU image compliant (no `ptxas`) while letting anyone who wants XLA's speed get
it with one command. See ADR 13.

## Steps

- [x] Tests first: `xla_compilation`, `compile`, `load`, the API loader, the fetch script, the
  compose wiring, the image with and without a mounted `ptxas`
- [x] `xla_compilation()` replaces the `XLA_COMPILATION` constant
- [x] `scripts/fetch_cuda_tools.py` and `make cuda-tools`
- [x] `docker-compose.xla.yml` and `scripts/compose-files.sh`
- [x] Docs, ADR 13
- [x] `make check` green locally; [ ] CI green
- [ ] Real run on the GPU with the fetched `ptxas`: XLA on, timings match the ADR

## Decisions

- Detect `ptxas` by file, not by a setting: nothing to configure, and it cannot be on when the
  file is missing.
- Fetch from the wheel `uv.lock` pins, so there is no second place to keep a version or checksum.
