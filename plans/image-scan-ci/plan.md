# Scan the image in CI

Goal: know every HIGH and CRITICAL CVE in the API image, fixable or not (decision: fail on all).

- [x] `image-scan` job: builds the image, writes a CycloneDX SBOM (uploaded as an artifact), runs
  Trivy 0.77.0 (pinned by digest) for vulnerabilities and secrets, `--severity HIGH,CRITICAL`,
  `--exit-code 1`, no `--ignore-unfixed`.
- [x] Test: `tests/unit/test_workflows.py::test_pipeline_scans_the_image_and_fails_on_every_serious_finding`.
- [ ] Not a required check: about 63 Debian findings have no fix yet (see
  `plans/image-vulnerabilities/plan.md`), so the job stays red until Debian ships fixes. Making it
  required would block every merge. Decision for the owner.
