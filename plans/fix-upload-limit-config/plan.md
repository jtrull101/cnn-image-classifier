# Fail fast on a bad upload limit

`IMG_CLASSIFIER_MAX_UPLOAD_BYTES` was read once at import, a typo silently became 10 MB, and `0`
or a negative number made every upload fail with `413`.

- [x] Failing tests: invalid values refused, startup fails, the limit in force is the current one.
- [x] `upload_limit.max_upload_bytes`, checked in the lifespan and on each upload; mutation scope.
