# Paging for the models and datasets lists

## Goal

`GET /api/v1/models` and `GET /api/v1/datasets` page like history and training jobs: `limit`, an
opaque `cursor`, `next_cursor` in the response, and `skip` for old clients.

## Approach

- Both lists are ordered by name; the cursor holds the last name returned (`pagination.page_by_name`),
  so a page continues correctly when items are added or removed between requests.
- Defaults keep old clients working: `limit` defaults to 100 (max 1000), more than either list holds
  in practice; `total` and `next_cursor` are added to the responses; nothing is removed.
  The models order changes from load order to name order.
- `make api-breaking` must report nothing breaking; the SDK is regenerated.

## Steps

- [x] Tests first (`test_pagination.py`, `test_list_paging.py`)
- [x] `page_by_name`, the shared `PageLimit`, `PageSkip`, `PageCursor` parameters, both routes
- [x] `make openapi`, `make sdk`, `make api-breaking`; mutation scope; `make check`
