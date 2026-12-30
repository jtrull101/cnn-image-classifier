# FastAPI UI enhancement

## Goal

A full-featured web interface for the classifier API: model comparison, batch processing, history and
analytics.

## Where the detail is

[`tracker.json`](tracker.json) is the project's original tracker, moved unchanged from the
repository root. It holds the phases, features, validation commands and session log. Some of its
commands predate the current `Makefile`.

## Steps

These statuses are copied from the tracker and were not re-verified.

- [ ] Phase 0 (in progress in the tracker)
- [x] Phase 1
- [x] Phase 2
- [ ] Phases 3 to 7

## Decisions

- `features.json` is now a short index of features; this plan keeps the detailed tracker.

## Comparison failure handling

At `2441eec8`, the phase summaries for 3 and 4 say pending while every
individual entry says completed. Keep the original tracker as historical
evidence. The browser suite passed 58 cases but only checked that /compare
loaded. Batch, history and analytics still lack HTML pages.

- [x] Reproduce the winner banner when every model returns ERROR.
- [x] Show a failure message and keep individual errors visible.
- [x] Check mixed results, valid zero confidence and the highest successful score.

Use Chromium with synthetic uploads and controlled API responses for positive
and negative cases. Check the actual endpoint separately. This change concerns
rendering only, with no added load, dependency, retry or concurrency behavior.

| Check | Evidence |
|---|---|
| Unit | The existing prediction router tests passed, including the per-model ERROR response. |
| Integration and negative | A stale model list triggered two failures on the live endpoint. Chromium reproduced the invalid banner before the fix and showed the alert afterwards. |
| Positive | A valid zero beat a failed model and the higher of two successful scores won. All 61 browser cases passed. |
| Accessibility | The alert initially measured 4.45:1 contrast. The corrected alert and both winning banners passed a scoped axe-core 4.10.3 check. |
| Mutation | Three temporary HTML mutations were caught by the browser cases. The changes only affect template markup. |
| Stress, chaos and load | Inapplicable to these visibility conditions. The request count, execution limits and failure behavior of the endpoint are unchanged. |

The assets rebuilt identically. The first full check passed 2,162 tests but three
Docker operations timed out while a separate system prune was running.
After the prune exited, the unchanged rerun passed all 2,190 tests with
96.77% coverage. Both test containers and the original image tag were gone
before the rerun. The rerun removed its own image successfully.

## Keep comparison inputs aligned with the pending request

- [x] Reproduce a replacement image appearing during an earlier comparison.
- [x] Lock file and model inputs until success or failure. Keep the preview aligned.
- [x] Verify release after both outcomes and test dropping a second file.

Use controlled Chromium responses to exercise pending, successful and failed
requests without sleeps. Check the rendered controls and inject markup faults.
No new service dependency or change to request volume, load or capacity.

Both pending-request tests reproduced the preview change before the fix.
The comparison fieldset now disables the file picker, Clear, model selectors
and submit button. Drag and drop cannot bypass the disabled controls.
Axe found low contrast while the buttons faded back in. Removing the
transition passed an immediate axe-core 4.10.3 fieldset scan during the
request and after both responses.

| Coverage | Result |
|---|---|
| Unit | Existing router tests passed. The change is declarative markup. |
| Integration and positive | All 63 Chromium cases passed, including HTTP success with stale models. |
| Negative and chaos | Both cases preserved the preview. An injected 503 released all controls. |
| Mutation | Removing the fieldset lock, drop guard or drag guard failed both cases independently. |
| Load and stress | Inapplicable to the markup change. Request capacity and server work are unchanged. |

The full check passed 2,190 tests with 96.77% coverage. The remaining
UI phases are still open.

## Single-image request isolation

- [x] Reproduce a preview or history mismatch when replacing an image during classification.
- [x] Lock all image, model and history inputs until the request settles.
- [x] Check accepted and failed requests, session history and restored controls.

Use Chromium to hold and release requests, including a 503 after a valid prediction.
Check accessibility and inject markup faults. Existing unit and integration coverage
run through make check. No server capacity or sustained load changes.

Both browser cases reproduced the replacement preview before the fix.
A disabled fieldset locks the controls during prediction, including the
previous result's reset button and keyboard-accessible model cards.
Drag and drop respects the same busy state.

| Coverage | Result |
|---|---|
| Unit and integration | Full check passed 2,190 tests at 96.73% coverage. |
| Positive | All 65 Chromium cases passed. Both history thumbnails matched the submitted image after success. |
| Negative and chaos | An injected 503 kept the first history entry intact and restored the controls. |
| Mutation | Removing the fieldset lock, drag guard or drop guard independently failed both cases. |
| Accessibility | Axe-core 4.10.3 found no fieldset violations while pending or after either response following contrast fixes. |
| Load and stress | Inapplicable. The markup does not increase server work or change capacity. |

## Stale prediction results

- [x] Reproduce the previous result remaining visible during retries and after failure.
- [x] Show the current result and chart only for the selected model after success.
- [x] Keep session history and reset controls available and verify recovery.

Use Chromium with delayed success, injected 503 and model changes. Check
the result panel, chart and history separately. Run the full checks and
inject markup faults. This visibility change adds no server work or capacity
requirements.

- [x] Exercise chart replacement without an Alpine proxy and run Stryker in the mutation job.

Both browser cases exposed the previous result during a new request.
Hiding the stale chart exposed a canvas ownership error on redraw.
Chart.js now looks up and destroys the registered chart directly.
The reset action remains available independently of the current scores.

| Coverage | Evidence |
|---|---|
| Unit | The extracted renderer passed creation, replacement, empty state and score checks in Node. |
| Integration and positive | All 65 browser cases passed. The final retry rendered the new model and 75/25 scores. |
| Negative and chaos | The delayed request, injected 503 and model change hid the previous result and preserved history. |
| Mutation | Stryker 10.1.1 killed all 36 renderer mutants. Four browser fault injections caught missing display guards and canvas disposal. |
| Stress and load | Inapplicable to the display change. Server traffic and capacity are unchanged. |

The chart test runs under make check. The mutation job runs it through
make mutation with pinned Node and the locked UI tools. Patched minimatch
and qs pins resolved four npm audit findings. Regenerated UI assets matched.
The full check hit Docker startup timeouts and Ryuk name conflicts on one
run. The unchanged rerun passed 2,196 Python tests at 96.85% coverage.

## Prediction preview order

- [x] Reproduce stale previews when a user replaces a pending or displayed file.
- [x] Keep only the active file's preview and verify clearing invalidates pending work.

Cover validation and out-of-order completion in Node and Chromium. Exercise
successful replacements, invalid files and delayed callbacks. Run Stryker.
No new server traffic or capacity change for load or stress testing.

Both Chromium cases failed before the change. A displayed image retained
its old URL under the next filename, and a delayed read overwrote a newer
preview. Resetting the display and checking file identity fixed both.
Node covered identical names, invalid replacements and clear during a read.
Stryker killed 51 of 51 preview and chart mutants. Axe flagged the upload
hint during replacement. Increasing contrast cleared all four fieldset scans.
All 67 Chromium cases passed. The full check passed 2,196 Python tests
with 96.77% coverage. Rebuilding the UI assets produced no changes.

## Comparison preview lifetime

- [x] Reproduce retained blob URLs on replacement and retained file selection after Clear.
- [x] Release obsolete previews and allow immediate reselection of the same upload.

Check state and repeated changes in Node with real blob URLs, browser
integration and recovery after clear in Chromium, and Stryker mutations.
Inject URL creation failure to verify the current preview survives.
No service requests or sustained server load changes.

Both new browser cases failed on 97b7a6a6. Chromium decoded a replaced
blob and retained the file input after Clear. Both now pass. Node verified
100 consecutive replacements, two clears and a failed allocation without
losing the active image. Stryker killed all 61 mutants including ten in
comparison preview handling. Axe found low contrast in the empty upload
hint after Clear. All five upload-zone scans passed after increasing contrast.
All 69 Chromium tests passed. The full check passed 2,198 tests at 96.73%
coverage. Rebuilding the committed assets produced no differences.

## Prediction read failure recovery

- [x] Reproduce file input retention and unhandled read failures in Chromium.
- [x] Clear failed selections, preserve later selections and verify same-file retry.

Cover current and superseded failures with deterministic FileReader faults,
Node state tests, browser integration, positive retry and negative privacy
checks, axe and Stryker. No throughput or capacity change for load or stress.

At 00c56a99 Clear kept the file path, a failed read left the alert empty
and a superseded read produced an unhandled ProgressEvent. All three
Chromium regressions passed after resetting the input and checking file
identity on failure. Node verified that identical filenames stay distinct.
All 69 Stryker mutants were killed and four fieldset axe scans passed.
All 71 Chromium tests passed. The full check passed 2,198 tests at 96.77%
coverage. Regenerating the UI assets produced no differences.

## Comparison selection changes

- [x] Reproduce stale scores and errors after changing checkboxes or bulk selection.
- [x] Invalidate stale outcomes, retain the upload and verify a new submission.

Cover state changes in Node, browser integration and positive retry after
a success or injected 503. Exercise checkbox, All and None paths and run
Stryker. No new traffic, concurrency or capacity limits for load or stress.

At 992b751c both checkbox and None retained the previous winner. All
kept a 503 alert after the selection changed. The first fix cleared a
valid result on a redundant All. Comparing model membership preserved
unchanged results. All three browser cases passed including resubmission.
Nine axe scans of the inputs and empty state passed. An overlapping
selection of equal length killed the surviving every-to-some mutant.
Stryker killed all 79 mutants.
All 74 Chromium tests passed. The full check passed 2,198 tests at 96.85%
coverage. Regenerating the UI assets produced no differences.

## Comparison inventory pagination

- [x] Reproduce a missing model on page two and a failed continuation in Chromium.
- [x] Collect pages before selection. Reject blank or repeated tokens and allow retry.
- [x] Test normal and invalid input in Node, large inventories and injected
  failure in Chromium, accessibility, mutation and full checks. No new service
  or capacity limit. Verify linear request counts for sustained pagination.

At f31541e9 Chromium showed only the first model and no retry control.
The new cases verify 101 choices, exact URL encoding, and recovery after
an injected second-page 503 with no partial selection. All 77 Chromium
tests passed. Four focused axe 4.14.1 scans passed after fixing the retry
message contrast. Regenerating assets produced no changes.

Ten Node cases passed, including malformed continuations and 50 synthetic
100-page reads within one second each, with exactly 5,000 requests.
This measures client processing only. Stryker reported 101 kills, one
timeout and zero survivors. The full check passed 2,198 tests at 96.73%.

## Shared model inventory

- [x] Reproduce missing second-page active models in prediction, model management and dashboard.
- [x] Share comparison pagination, preserving the first active model and atomic
  failure behavior. Keep the active-name-only header on a single request.
- [x] Run Node cursor, negative, load and mutation tests and the full browser
  suite including injected continuation outage and the 101-model boundary.

At 858da844 the dashboard and management cards omitted the active model
and the prediction selector was blank. All three page-two cases passed
after sharing the loader. All 80 Chromium cases and three focused axe scans
passed after fixing contrast on the active model card. The 11 Node tests
include a 5,000-page synthetic load and malformed cursors. Stryker detected
103 mutants (102 kills and one timeout). All 1,012 API unit tests passed
with the repository pytest configuration.

- [x] Finish make check locally after Docker recovered. Earlier socket timeouts
  and a Ryuk conflict stopped the run at 51 passes, 3 failures and 6 errors.

## Dataset inventory

- [x] Reproduce missing rows and incorrect totals with multiple dataset pages.
- [x] Use the shared inventory loader and keep failures atomic on refresh.
- [x] Test valid and malformed continuations, an interrupted refresh with
  recovery, large inventories, sustained client paging, mutation and axe.

At 20024cc3 Chromium showed 1 of 2 and 100 of 101 datasets. The shared
loader now preserves the previous inventory and item total through a
second-page 503. A successful refresh replaces both and clears the alert.
All 82 browser tests and four focused axe scans passed. Twelve Node tests
covered cursor handling and sustained client paging. Stryker killed 109
mutants with one timeout and no survivors. Rebuilding UI assets produced
no differences. Local make check passed 2,200 tests at 96.85% coverage,
including the container cases that previously timed out.

### Offline inventory and prediction integration

- [x] Combine fa776691 with 263a0176 and preserve both sets of prediction tests.
- [x] Verify the npm lock, rebuild assets in a fresh directory and compare bytes.
- [x] Verify both dashboard mutation tasks and the isolated Chromium suite.
- [ ] Complete make check after the Pillow audit clears.

Both lockfiles agreed on all shared packages. npm ci succeeded and the
npm audit reported zero vulnerabilities. All 12 Node tests, 625 Python
checks and 85 offline browser cases passed, including failed requests,
stale previews, pagination, bursts and sustained reads. The integrity tool
killed all 30 mutants. Stryker killed 109 and detected one timeout. The JSON
report identified the timeout as removal of the whole inventory loop body,
which leaves a nonempty cursor unchanged. No survivors or exclusions.
Formatting, lint and types passed. The full check stopped at CVE-2026-137940.
Download stream work remains on the separate ui-audit branch.

### Training stream integration

- [x] Reproduce missing recovery with the offline dashboard.
- [x] Subscribe to queued and running jobs, preserve terminal updates and close stale streams.
- [x] Verify disconnects, malformed frames, rapid changes, live cancellation and mutation.

Adapted ce92e951 and 2a5432f7 to the offline dashboard at 711600e1.
The three disconnect tests initially failed because the resume button was
missing. After integration, all 89 isolated Chromium cases passed, including
an actual queued job cancelled over the API. The three intercepted streams
resumed without a second submission or a status read. All 23 Node tests
passed, including invalid frames, stale list responses and 5,000 subscription
switches under one second. All 68 training mutants were killed. Across the
dashboard Stryker killed 177 and detected one inventory timeout.

All 650 focused Python checks, formatting, lint and types passed. A fresh
asset build matched the tracked output and npm audit was clean. The full
check stopped at Pillow CVE-2026-137940 before the wider Python suite.

### Feature 6.4 on the integrated dashboard

- [x] Replace the duplicate README usage heading and broken code block.
- [x] Adapt the browser and API guide from 085ed4e3 to include live training recovery.
- [x] Verify all 35 documented HTTP operations against OpenAPI, including six browser routes.

Two regression cases failed before integration. All three navigation tests passed
afterwards. The strict build passed and 56 rendered local links resolved,
including fragments. Fish parsed the example and delivered the synthetic
bearer header to a local stand-in for curl. No live credentials were used.
Stress, chaos, load and mutation do not apply to prose changes. The full
check stopped at the Pillow audit.

### Isolate analytics startup

- [x] Reproduce three analytics setup failures in the parallel dashboard tests.
- [x] Use the fixture's private SQLite engine for startup and requests.

The request dependency override alone left Alembic opening a shared file.
Workers reported a locked or inaccessible database. Both parallel reruns
passed the analytics cases. The final selection passed 183 tests. This
changes only the unit fixture. No production database or migration changed.

### Batch privacy and viewer departures before feature 5.2

- [x] Reproduce filename exposure and disconnects during all three progress phases.
- [x] Share counts and retain filenames in the uploader response.
- [x] Replace raw warning details with position and outcome. Preserve stack
  locations for unexpected failures without logging the cause or its chain.
- [x] Snapshot each audience and recheck membership before sending each frame.
- [x] Verify the rebuilt image with signed-in observers.
- [ ] Pass the full check once the Pillow audit clears.

Six cases failed before integrating the changes from 52525eb2. Two new
exceptions containing the filename exposed a remaining leak in those changes.
The older log contract required private exception details. Tests now require
an exact safe warning and reject the private path, SQL text and filename.
Saved history remains shared. Use save_to_history=false to avoid persistence.

| Coverage | Result |
| --- | --- |
| Unit | 183 focused tests and all 2,353 unit tests passed. |
| Positive and negative | Successful, refused and failed uploads kept filenames in the response and out of progress and logs. |
| Stress | All 64 viewers left during the first send in room and global broadcasts. Later sends reached none of them. |
| Chaos | Disconnects at start, item and completion retained one successful result and delivery to the remaining viewer. |
| Integration | Both nginx and Keycloak observer cases passed on image 2ab6d0825700 after verifying four source hashes. |
| Load | 20 viewers received 400 ordered frames with p95 gap below two seconds. |
| Mutation | All 17 notification and two recipient mutants killed. Disposable route changes restoring raw tracebacks, refusals and filenames each failed the matching privacy test. |

Ruff, Pyright and strict docs passed. The full check stopped at the
Pillow 13.0.0 audit for CVE-2026-137940.

### Accessible current page

- [x] Reproduce the missing current-page announcement on desktop and mobile.
- [x] Expose one visible current link on every route and verify contrasts.
- [x] Run browser tests and challenge the active and inactive link conditions.

All six Chromium cases reproduced missing aria-current. Axe also found
insufficient contrast in the mobile Active Model label. Use full text
color and underline the active link. A shared template macro renders both
menus. The link inventory includes its rendered destinations.

| Coverage | Result |
| --- | --- |
| Unit and negative | 16 template cases passed, including an unknown path. |
| Integration and positive | 95 Chromium cases passed. Keyboard navigation and axe-core 4.10.3 passed across six routes at 375 and 1280 pixels. The temporary axe probe awaits only the menu transition because the status indicator animates continuously. |
| Mutation | Detected five in-memory template faults covering missing, inverted, partial and single-layout current links. |
| Stress, chaos and load | Inapplicable to static navigation markup with unchanged requests and no new services. |

Rebuilding CSS picked up a Python comment as a DaisyUI utility. Rewording
it kept the bundle change to underline spacing. Ruff and Pyright passed.
The full check still stops at the Pillow 13.0.0 audit.

### Navigation at responsive breakpoints

- [x] Exercise the menu between 320 and 1440 pixels with and without a long model name.
- [x] Keep every visible link and status inside the viewport without clipping names.
- [x] Check Chromium layout, keyboard access, contrast and responsive style mutations.

Seven of eight original width cases reproduced horizontal scrolling.
The 768-pixel layout overflowed without a model. Three mobile and three
desktop widths overflowed with a 131-character name. The links now wrap
below the brand at tablet widths and names break inside their status area.

| Coverage | Result |
| --- | --- |
| Unit | 16 template and route tests passed. |
| Integration and positive | All 111 browser tests passed. Axe-core 4.10.3 passed 16 viewport and model combinations using the rendered menu opacity to confirm visibility. |
| Negative and stress | Empty and unbroken names passed from 320 to 1440 pixels. |
| Mutation | Removing name wrapping restored overflow in all six layouts showing the long name. |
| Chaos and load | Inapplicable to layout styles with unchanged network and request behavior. |

Pyright and lint passed. The full check stopped at the Pillow audit.

### Training subscription teardown

- [x] Reproduce a delayed training response reopening a subscription after teardown.
- [x] Guard job selection after teardown while preserving normal resume.
- [x] Verify unit, browser, positive resume, negative late selection, rapid switching,
      interrupted streams, sustained events and mutation coverage.

Two unit tests reproduced late subscriptions. A browser test then caught stale
notifications and refreshes. Seven browser cases passed, including interrupted
streams, resume, cancellation and late success, rejection and disconnection.
Rapid switching and sustained updates passed in the chart suite. Stryker killed
all 71 training mutations in the extracted subscription logic. The submission
handler itself has browser coverage only. One inventory mutation timed out.
The Pillow audit still blocks the full check.

### Recover from a missed cancellation

EventSource hides HTTP status from the page. A disconnected job may have been
removed or may still be running. Let the user stop watching explicitly without
cancelling, polling, resubmitting or assuming the job ended.

- [x] Reproduce a failed reconnect after cancellation and test the release action.
- [x] Preserve resume on transient errors and prevent stale events from changing a new job.
- [x] Verify unit, browser, success, rejection, repeated disconnects, load and mutations.

| Coverage | Result |
| --- | --- |
| Unit and positive | Passed dismissal, stale callbacks and normal resume in 27 UI tests. |
| Browser integration | Nine Chromium cases passed, including a live cancellation. |
| Negative and chaos | Injected 404 and 503 after disconnect. Both recovered without another submission. |
| Stress and load | 5,000 disconnect and dismissal cycles passed within one second. |
| Mutation | All 75 training mutants killed. One unrelated inventory timeout. |

Axe found low contrast during button color transitions. Both actions now
change immediately. Axe and overflow checks passed at 320, 375 and 1280 pixels
for both errors. The Pillow audit still blocks the full check.

### Refresh after a training disconnect

- [x] Reproduce an interrupted selection remaining locked after a terminal refresh.
- [x] Reconcile only matching terminal updates and protect later selections.
- [x] Verify success, failure, cancellation, stale lists and mutations.

Review of 61491c50 found that a final list snapshot left the interrupted
selection locked. Three unit cases failed before the fix. A refresh now
resolves the matching selection on completion, failure or cancellation.
A missing row, running job or different ID cannot release it.

| Scope | Result |
| --- | --- |
| Unit and positive | All three terminal states passed. |
| Integration and chaos | 12 Chromium cases passed, including refresh after stream loss and live cancellation. |
| Negative | Stale responses left dismissed and replacement selections alone. |
| Load and stress | 5,000 interruption cycles including stale list delivery passed in one second. |
| Mutation | Killed 86 training mutations. One unrelated inventory timeout. |

The finding resets the review streak. The full check stopped at the Pillow audit.

### Prediction progress on retry

- [x] Reproduce stale progress reset while the second response is pending.
- [x] Reset progress on completion and verify both successful and failed retries.

Both retry cases reproduced a reset from 40% to zero after the previous
timer fired. The hidden bar now resets synchronously. The controlled clock
checks idle progress and advances beyond the old timer during a pending
second request. All 22 prediction browser cases passed, including success and
503 recovery. The old timer failed both checks. The change adds no requests
or backend work. The Pillow audit blocks make check.

### Model action path identity

- [x] Reproduce truncated model names during activation and unload with a
  prefix collision and intercepted browser requests.
- [x] Encode a model name once as one path segment in every selector.
- [ ] Verify unit, browser, negative collision and mutation cases. Check
  normal names and transport compatibility. No new dependency or I/O.

Chromium reproduced DELETE /models/brain for brain#2. Activation and
unload also changed aliases containing question marks or percent escapes.
All four callers now encode the segment once through the shared modelPath
helper. The intercepted requests cannot modify real models. All 35
dashboard and model browser tests and 35 JavaScript cases passed.
Stryker killed 197 mutants with no survivors. One timeout removes the
entire inventory pagination loop body, preventing the cursor advancing.
The JSON report confirmed every mutation of modelPath was killed.
A live test loads an alias over RPC and uses HTTP to activate and unload
it, then checks the complete registry against its original state.

### Active model after unload

- [x] Reproduce incorrect active selection with two surviving models whose
  alphabetical order differs from registration order.
- [x] Refresh the server selection after unloading the active model.
- [x] Verify success, failed refresh and failed deletion without guessing
  which surviving model is active.

Review of 25957e1a found the selection bug. The history and prediction
reviews found no further issues. The review streak restarts with the fix.
Browser tests reproduced both wrong selections before the change. All 38
browser and 38 JavaScript cases now pass, including a refused delete and a
failed inventory refresh. Stryker killed all 19 unload mutants. Across the
suite it killed 216 and timed out on one inventory mutant. Live integration,
stress and load checks on this revision remain outstanding.

### Late startup inventory

- [x] Reproduce a stale global selection after a successful unload or failed refresh.
- [x] Keep explicit selections, including null, authoritative over startup data.
- [x] Exercise the ordering in Chromium and mutate the startup guard.

Review of 2f24005b found that app.js could restore a deleted alias after
the models page had already selected the server's replacement.

Review of 2f24005b against 6128425b confirmed listener stop registration
before start, separate overflow queues, and optional metrics with presence
checks. The image builds bindings offline. Download logging strips query
strings. The delayed inventory finding resets the review count.

Chromium showed the deleted name replacing both the server's new selection
and an explicit null. Normal and delayed responses now pass for successful
unload, failed refresh and refused deletion. All 76 browser cases and 42
JavaScript cases passed. Stryker killed eight selection mutants, 224 overall,
with one inventory timeout. Formatting, lint and types passed. The Pillow
audit blocks make check. Real stack integration, stress, chaos and load
verification on the combined revision remain pending.

### Startup selection callback coverage

- [x] Exercise the served startup fetch and response callbacks alongside the store.
- [x] Verify successful startup, explicit choices, missing Alpine and failed responses.
- [x] Mutate the entire startup chain using Stryker.

Review of cabdc9ae against 6128425b confirmed model path precedence and
listener cleanup, but the startup callback was outside the extracted store
methods. This reset the review count. Tests now exercise the fetch chain,
including success, stale data after an explicit selection or clear, failed
HTTP and network requests and unavailable Alpine. All 48 JavaScript cases
passed. Stryker killed all 17 selection mutants and 233 overall. One inventory
mutant timed out. The dependency audit still fails on CVE-2026-137940.

### Dashboard recent results

- [x] Reproduce the automatic shared history read against the JSON endpoint.
- [x] Keep the newest five successful results in page memory and render labels as text.
- [x] Test empty, overflow, duplicate labels, reload and unavailable history in Chromium.
- [x] Mutation-test the bounded update.
- [ ] Pass make check after a patched Pillow release.

The dashboard preview needs no shared archive access. Existing persistence and
archive permissions remain separate decisions. Burst updates exercise the bound.

The failing Chromium test observed a shared history request on page load.
The endpoint returns JSON while the previous test fixture supplied HTML.
The preview now renders model and class as text. Reload clears the preview.
This does not change existing browser storage or server persistence.

| Check | Result |
| --- | --- |
| Unit and positive | 50 Node tests passed. Older lists remained unchanged. |
| Integration and negative | Nine Chromium tests passed, including empty state, literal markup, duplicate classes, reload and axe on the preview. |
| Stress | 100 consecutive results retained only the newest five in order. |
| Chaos | A 503 route trap recorded no shared history requests before or after reload. |
| Load | No service call or throughput target for the in-memory preview. |
| Mutation | All 21 selection mutants killed. Overall 237 killed, one timeout outside selection, zero survivors. |
| CI | 38 workflow tests and actionlint passed. make check stopped on CVE-2026-137940. |

Use the same axe-core 4.10.3 as the batch page for accessibility tests.
The npm audit flagged the old minimatch override. Pinning 11.0.25 cleared both findings.

### Quick prediction upload ownership

- [x] Reproduce a file replacement during a delayed dashboard prediction.
- [x] Protect picker changes, drops and clearing while the upload is in flight.
- [x] Verify success, failure, retry, history identity and restored controls.
- [x] Exercise guard removal with Stryker.
- [ ] Pass the full check.

Use a real browser file input with a synthetic PNG and controlled HTTP replies.
The server request, preview and saved filename must refer to the same file.

Both Chromium cases reproduced the issue before the fix. The request carried
first.png while a drop changed the active filename to second.png. The upload
component now allows file changes only while idle.

| Coverage | Evidence |
| --- | --- |
| Unit | 52 Node tests passed, including the ready and submitting states. |
| Integration and positive | 11 dashboard browser tests passed. The browser posted a synthetic PNG and displayed the controlled response. |
| Negative and stress | An overlapping drop and picker change could not replace the submitted file. Clear was disabled until completion. |
| Chaos | An injected 503 produced no new preview. Retry preserved the original filename and restored controls. |
| Load | No new requests or throughput changes. This guard only controls local file selection. |
| Mutation | All seven dashboard mutants killed. Across the suite 240 killed, one inventory timeout and no survivors. |
| Full check | Pyright passed separately. make check stopped at the Pillow 13.0.0 audit on CVE-2026-137940. |
