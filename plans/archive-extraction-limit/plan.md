# Limit what a downloaded dataset archive may unpack to

Goal: a small download must not be able to fill the disk.

Approach: before writing, check the ZIP's declared size and its count of files and folders
against configurable limits, and the size against free space.

- [x] Failing tests: both limits, free space, understated headers, cleanup, compression bomb.
- [x] `safe_extract` module, used by URL and Kaggle downloads.
- [x] Settings in compose, `.env.example` and `docs/DATASET_SAFETY.md`; mutation scope.

Decisions:

- Declared sizes are trusted because `zipfile` never writes more than an entry declares.
- Defaults: 20 GiB (twice the download limit) and 1,000,000 files and folders.
- Out of scope: `img_classifier_utils.extract_archive`, which only unpacks the operator's own
  configured dataset.
