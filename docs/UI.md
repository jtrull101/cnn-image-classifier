# Browser and HTTP API guide

For a local trial, follow [Keycloak sign-in](SSO.md#run-it-alone-with-its-own-keycloak)
and open `https://localhost`. Use the **viewer** account to classify images.
Use **creator** to load models, manage datasets or start training. The browser
uses the signed-in session. Scripts need a bearer token.

## Classify an image

1. Open **Models** and check **Loaded Models**. If the list is empty, ask a
   creator to select a file under **Available on Disk** and use **Load Model**.
   The path refers to the classifier's filesystem. **Activate** changes the
   default for other callers that omit a model name.
2. Open **Predict**, choose a model and drop a small JPEG or PNG into the upload
   area. The default API limit is 10 MiB per image. Deployments can change it
   with `IMG_CLASSIFIER_MAX_UPLOAD_BYTES`.
3. Review **Save to history** before selecting **Classify Image**. Saving is
   on by default and includes the filename, a thumbnail and the result.
   **Session tag** helps filter records. It does not control who can read them.
   Use synthetic images and anonymous filenames on shared deployments.
4. Read the predicted class and confidence, then check **All Classes** for
   alternatives. To compare two loaded models on the same image, open
   **Compare**, select both models and run the comparison. The highest
   confidence on one image does not establish which model is most accurate.
   A class of `ERROR` means that model failed to produce a prediction.

The dashboard's **Quick Prediction** uses the active model and saves history
by default. Use **Predict** when you need to turn saving off.

## Prepare data and train

1. As a creator, open **Datasets**. Check **Local Datasets** first. To add
   data, supply a [public HTTPS archive](DATASET_SAFETY.md) or configure
   [Kaggle downloads](KAGGLE.md). Wait for the download job to complete.
2. Open **Train Model**, enter the server-side **Dataset Path** and select **Analyze**.
   Check the detected classes and [dataset layout](DATASETS.md) before starting.
3. Review the training parameters and choose **Start Training** once.
   **Training Status** follows the submitted job. Select a row in
   **Recent Training Jobs** to follow a different job.
4. If updates stop and the disconnect alert appears, choose **Resume training updates**.
   This reconnects to the same job and retrieves its latest status. After
   reloading the page, select the existing job in **Recent Training Jobs**.
   Starting training again creates a separate request.

## Call the API from fish

Start with an active model. Obtain a service access token using the
[local client credentials flow](SSO.md#run-it-alone-with-its-own-keycloak).
From the repository root, paste only the access token at the hidden prompt.
The command passes it to curl on standard input and disables history for
this request.

```fish
begin
    read --local --silent --prompt-str 'Access token: ' token
    printf 'Authorization: Bearer %s\n' "$token" | curl --fail-with-body --silent --show-error \
        --cacert nginx/certs/cert.pem --header @- \
        --form 'file=@images/006-11.jpg;filename=sample.jpg;type=image/jpeg' \
        'https://localhost/api/v1/predict?save_to_history=false'
end
```

A successful response includes `class_name`, `confidence`, `probabilities`
and `model_name`. To select a loaded model explicitly, add the URL-encoded
`model_name` query parameter. See the [generated TypeScript client](SDK.md)
for Angular applications.

## Browser routes

| Page | Request |
|---|---|
| Dashboard and recent predictions | `GET /` |
| Single image prediction | `GET /predict` |
| Model comparison | `GET /compare` |
| Model management | `GET /models-ui` |
| Dataset management | `GET /datasets-ui` |
| Training | `GET /train` |

## HTTP operations

Use the interactive schema at `/docs` for request fields and response examples.
All `/api/v1` operations require a classifier role. Creator operations include
all changes under models, datasets and training, including dataset analysis.

| Task | Request |
|---|---|
| Check service health without a token | `GET /health` |
| List loaded models or discover files | `GET /api/v1/models`, `GET /api/v1/models/discover` |
| Inspect a loaded model | `GET /api/v1/models/{model_name}` |
| Load, activate or unload a model | `POST /api/v1/models/load`, `POST /api/v1/models/{model_name}/activate`, `DELETE /api/v1/models/{model_name}` |
| Predict with a multipart field named `file` | `POST /api/v1/predict` |
| Compare one `file` with repeated `model_names` query parameters | `POST /api/v1/predict/compare` |
| Send up to 100 multipart fields named `files` | `POST /api/v1/predict/batch` |
| List or delete datasets | `GET /api/v1/datasets`, `DELETE /api/v1/datasets/{dataset_name}` |
| Start a download | `POST /api/v1/datasets/download/url`, `POST /api/v1/datasets/download/kaggle` |
| Read download status or stream events | `GET /api/v1/datasets/download/{job_id}`, `GET /api/v1/datasets/download/{job_id}/events` |
| Analyze a dataset or start training | `POST /api/v1/training/dataset-info`, `POST /api/v1/training/start` |
| List training jobs or read one status | `GET /api/v1/training/jobs`, `GET /api/v1/training/status/{job_id}` |
| Stream training events or cancel tracking | `GET /api/v1/training/jobs/{job_id}/events`, `DELETE /api/v1/training/jobs/{job_id}` |
| Browse history or read one prediction | `GET /api/v1/history`, `GET /api/v1/history/{prediction_id}` |
| Sync or remove history records | `POST /api/v1/history/sync`, `DELETE /api/v1/history/{prediction_id}` |
| Download history with `export_format=json` or `export_format=csv` | `GET /api/v1/history/export` |
| Read analytics | `GET /api/v1/analytics/summary`, `GET /api/v1/analytics/performance` |

For batch results, check both `results` and `errors` even on HTTP 200. Use
distinct anonymous filenames to identify each item. Set the query parameter
`save_to_history=false` to avoid storing batch predictions. Connected users can see batch counts.
Only the uploader receives filenames in the batch response. Saved history
can still expose filenames to other users.

For paginated lists, pass `next_cursor` back as `cursor` with the same filters
until there is no next cursor. Keep cursors opaque.

### Sync and export prediction history

After a sync, check `synced`, `skipped` and `errors`. Correct the rejected
records and resend only those rows. A nonempty `image_hash` already saved
in the archive or earlier in the same request counts as a duplicate.
Rows without a hash can be saved again. A session label filters records
but does not restrict who can read them.

Exports use the same newest-first order as history pages. For equal times,
the higher prediction ID comes first. The `start_date` and `end_date`
bounds are inclusive. Sync and export treat timestamps without an offset
as UTC. For example, `2026-05-01T01:30:00+05:00` selects the same instant
as `2026-04-30T20:30:00Z`. Encode the plus sign as `%2B` when constructing
a query string manually.

## Recover from failures

- **401 or 403** — Renew an expired token or check the
  [required role](SSO.md#roles). A browser login does not give a script credentials.
- **413** — Reduce the file size and check both proxy and application limits.
- **Job submission timed out** — Use a unique `Idempotency-Key` on the original
  training or download request. Repeat the same request with the same key.
  Keys are held in memory and lost on restart. See [retry semantics](adr/0019-accept-idempotency-keys-on-job-starting-requests.md).
- **Progress disconnected** — Subscribe to the job's `/events` endpoint
  for the current snapshot and subsequent changes. A terminal event ends
  the stream. Removing a training job ends tracking while the worker may
  still be running.

For API errors, read the problem document's `detail` and include the
`X-Trace-Id` response header when reporting a failure. Keep tokens, images
and private filenames out of reports.
