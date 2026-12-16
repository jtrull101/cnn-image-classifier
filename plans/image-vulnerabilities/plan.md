# Vulnerabilities in the API image

Trivy 0.77.0 (HIGH and CRITICAL) found 72 OS and 5 Python findings in the built image.

- [x] Python: urllib3 and msgpack were pip's vendored copies. pip is removed from the runtime image
  (test: `test_image_has_no_package_manager`).
- [x] OS packages with a Debian fix (libc6, openssl, libzstd) are fixed by `apt-get upgrade`.
- [x] The 63 OS findings without a Debian fix are gone: the distroless image passes the scan.
- [x] CI job running Trivy, plus an SBOM (`plans/image-scan-ci`).
