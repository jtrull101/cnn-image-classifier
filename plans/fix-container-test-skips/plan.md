# Fail broken container tests

## Goal

CI cannot pass while the container tests are not actually running.

## Steps

- [x] Fail on a failed image build or a container that never becomes healthy
- [x] Fail when Docker is unavailable in CI; keep the skip on developer machines
