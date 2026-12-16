# 20. Publish the SDK to GitHub Packages on a tag

Date: 2026-12-16

## Status

Accepted.

## Context

The Angular client in `sdk/typescript` ([ADR 17](0017-generate-an-angular-client-and-remove-the-api-aliases.md))
was private and only type-checked. A frontend in another repository needs to install it, at a version
that matches an API release.

## Decision

- Publish to GitHub Packages (`npm.pkg.github.com`). CI already has `GITHUB_TOKEN`, so no new secret
  is stored. The registry requires the scope to be the repository owner's, so the package is
  `@jtrull101/api-client` (it was `@img-classifier/api-client`, never published).
- Publish when an `sdk-vX.Y.Z` tag is pushed (`publish-sdk.yml`). The prefix keeps it apart from the
  `v*` tags of the container image. `scripts/check_sdk_tag.sh` fails a tag that does not match the
  version in `package.json`. The job re-runs `make sdk-check` and `make sdk-build` first.
- The package ships `dist` only, compiled by `ngc` with `compilationMode: partial`, so the consuming
  app's Angular compiler links it. No `ng-packagr`: the generated client has one entry point, and
  `ngc` is already a pinned dependency.

## Consequences

- Installing needs a token with `read:packages`, even though the repository is public. Moving to
  npmjs later would remove that and allow provenance, which GitHub Packages does not support.
- A version cannot be republished. A bad release is fixed with the next version.
- Bumping `version` is a manual step in the PR that changes the spec.
