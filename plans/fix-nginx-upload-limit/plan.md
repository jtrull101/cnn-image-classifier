# nginx refused images over 1 MB

nginx's default `client_max_body_size` is 1 MB, below the API's 10 MB per-file limit, so browsers
and scripts going through nginx got `413` for ordinary photos.

- [x] Failing test: a 5 MB and an 8 MB upload through nginx (`test_nginx_sso.py`).
- [x] `client_max_body_size ${IMG_CLASSIFIER_MAX_BODY_SIZE}`, default `1g` in compose (a batch holds
  up to 100 files); the API still limits each file.
- [x] `.env.example`, compose default test.
