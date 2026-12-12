# Publish the image without a registry layer cache

The publish run for #155 failed: exporting the registry build cache made ghcr answer 400 Bad
Request for the multi-gigabyte CUDA layer, after about ten minutes of uploading. The CI Docker job
had the same problem with the Actions cache and stalled for 40 minutes.

- [x] Test: no workflow's image build uses `cache-from` or `cache-to`
- [x] Remove them from `publish.yml`
- [ ] Watch the next publish run on `main` and confirm the image is pushed
