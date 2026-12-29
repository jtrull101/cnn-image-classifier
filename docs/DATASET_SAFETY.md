# Dataset paths and downloads

## Paths

The datasets directory is `$IMG_CLASSIFIER_WORKING_DIR/datasets`, or
`~/.local/share/img_classifier/datasets`.

- `POST /api/v1/training/dataset-info` and `/api/v1/training/start` take a `dataset_path`: a folder name
  relative to that directory, or an absolute path inside it. Anything else, including `..` and
  symlinks that lead outside, answers `403`.
- A download `name` that would write outside the directory answers `400`.

For container deployments, mount the writable working directory, including
its `datasets` child, on one filesystem. The default Compose volume already
does this. Mounting only `datasets` can leave its parent read-only or place
temporary extraction and the destination on different filesystems.

## Downloads

`POST /api/v1/datasets/download/url` and Kaggle downloads:

| Rule | Result when broken |
|---|---|
| `https` only, no credentials in the URL | `400` at request time |
| Every address of the host is public (no loopback, private, link-local, multicast) | job `failed` |
| The connection goes to the checked address; TLS verifies the host name | job `failed` |
| At most 5 redirects, each checked; `Authorization` is dropped on another origin | job `failed` |
| `IMG_CLASSIFIER_MAX_DOWNLOAD_BYTES` (default 10 GiB) | job `failed`, partial file removed |
| `IMG_CLASSIFIER_MAX_DOWNLOAD_SECONDS` (default 3600) | job `failed`, partial file removed |

`HTTP_PROXY` and `HTTPS_PROXY` are ignored for dataset downloads, because a proxy would resolve
the host again without these checks.

The download worker keeps each transfer in a private file. Only the URL path
contributes to the filename, with the host as a fallback. A signed query
stays in the request to the origin. For a raw file, a name collision adds a
unique prefix. Use the completed job’s `dataset_path` to locate the result.
The volume must support hard links for raw file publication.

## Extraction

The worker checks a ZIP before extracting it into a private directory beside
`datasets`. Only a complete dataset enters the inventory. The volume must
support an atomic directory rename that refuses existing destinations.
If the target already exists, even as an empty directory, the job fails and
leaves it untouched. Choose a new download name to keep both datasets.
A refused or damaged archive fails the job and is removed.

| Rule | Result when broken |
|---|---|
| Contents at most `IMG_CLASSIFIER_MAX_EXTRACT_BYTES` (default 20 GiB) | job `failed` |
| At most `IMG_CLASSIFIER_MAX_EXTRACT_ENTRIES` (default 1000000) files and folders | job `failed` |
| Contents fit the free disk space | job `failed` |

Jobs running at the same time each check the free space on their own.
