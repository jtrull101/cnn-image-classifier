# Automatic branch CI

Run the existing CI push jobs on every branch, including nested feature names.
Keep tag releases, PR destinations and manual full-suite dispatch separate.

- [x] Reproduce missing checks on feature branches.
- [x] Match every branch with the GitHub Actions recursive wildcard.
- [x] Run all 34 workflow tests and actionlint on the standalone change.
- [x] Confirm the trigger on dashboard push 04c09186 in Actions run 52396094090.
- [x] Verify the standalone branch push in [run 52501397818](https://github.com/jtrull101/cnn-image-classifier/actions/runs/52501397818).
      Eight jobs passed at 2ee6e76c. The manual suite stayed idle.
- [x] Combine with the tested-revision publication fix at 5c40b765.
      All 40 workflow tests and actionlint passed locally.
- [ ] Resolve CVE-2026-137940 in Pillow and rerun the security scan.

The old push filter matched only main and develop. The regression test
failed on main at 6128425b and both feature branches before the change. The recursive branch
filter includes nested names and leaves tags to release workflows.
The workflow tests and actionlint passed locally. PR destinations and
manual dispatch stayed unchanged. No runtime service or capacity changed,
so load, stress and fault injection do not apply. Restoring the original
filter reproduces the failing test. The local full check still stops at
the Pillow audit.
