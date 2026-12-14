# MIT LICENSE file

## Goal

Ship the license the README badge and every package's metadata already name, so the code can be
open sourced.

## Steps

- [x] Test first: LICENSE is the MIT text, every package says MIT, README links it
- [x] `LICENSE` (MIT, copyright 2026 Jonathan Trull)
- [x] README License section, with the NVIDIA libraries carved out (ADR 12, `docs/GPU.md`)

## Decisions

- MIT, because the README badge and all package manifests already say it.
- NVIDIA's libraries are not covered: the repo holds none of them, and the image keeps them under
  NVIDIA's license.
