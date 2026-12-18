# 22. Use UBI Micro for the API runtime

Date: 2026-12-18

## Status

Proposed. Supersedes the runtime base choice in
[ADR 11](0011-run-on-the-gpu-by-default-in-a-distroless-image.md).

## Context

The [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-146838)
lists the glibc in the Debian 13 runtime as vulnerable. The image scan fails on both
main and new branches. The public Chainguard glibc image lacks a versioned release tag.

## Decision

Pin Red Hat UBI Micro by build tag and digest. Its glibc 2.39-147.el10_3.3 RPM
records the fix for CVE-2026-146838 under RHEL-329128. Remove the shell and keep UID
10001, the official Python interpreter, the locked CUDA dependencies and the GPU policy.
Copy the CA bundle and C++ runtime alongside the other Debian libraries.

## Consequences

UBI Micro retains core utilities and the RPM database. Trivy can still inventory the
base packages. Copied Debian libraries have no RPM records, so verify native imports,
TLS trust and CPU and GPU startup on upgrades. The interpreter and extensions must
remain compatible with UBI's older glibc. UBI 10 requires x86-64-v3 on AMD64 hosts.
