# Add a tag to an already published image

Health Scan AI pins images by exact tag and digest, and the API-key image (digest `sha256:278a4094…2694`,
built from `b48d6c1`) only has `latest`. This tool has no registry write access locally, so a manual workflow
adds the tag with the repository's token.

- [x] `retag-image.yml`: `workflow_dispatch` with `digest` and `tag`, `packages: write` only
- [x] Inputs reach the script only through the environment and are validated; `latest` and existing tags are refused
- [x] Tests in `tests/unit/test_workflows.py`
- [x] Run once on 2026-12-13: digest `sha256:278a409409fa4ca69f6d02884c5b1345ccb822c490b2b761506da5606b472694`,
  tag `sha-b48d6c1f555f0ac85fc3672c3f9653bb45a207fa`. Health Scan AI's `main` does not reference the
  image yet.
