# HealthScanAI classifier HTTP baseline

Use the Java measurements below to compare the first three operations in the
[gRPC trial](plan.md). The caller was the generated HealthScanAI client from
[ebdc0b8](https://github.com/jtrull101/health-scan-ai/tree/ebdc0b880c917fc37c4d0d54e3787873ffd658d1/backend/cnn-client).
The classifier image was built at `27d7e944` before the test-only changes merged in
`0ebdc818`. Measurements were taken on 2026-12-18.

## Results

All 900 measured requests across three independent runs succeeded. Each cell is
the median of the three per-run statistics. The figures describe this workload
on a single machine. They do not establish production capacity.

| Operation | p50 ms | p95 ms | p99 ms | Calls/s |
|---|---:|---:|---:|---:|
| Health | 2.55 | 3.49 | 18.04 | 1207.49 |
| List models | 5.06 | 7.04 | 8.53 | 768.97 |
| Predict | 94.92 | 124.11 | 140.64 | 40.31 |

| Run | Operation | p50 ms | p95 ms | p99 ms | Calls/s |
|---|---|---:|---:|---:|---:|
| 1 | Health | 2.55 | 3.49 | 18.04 | 1207.49 |
| 1 | List models | 4.72 | 5.91 | 8.53 | 839.90 |
| 1 | Predict | 99.10 | 124.11 | 140.64 | 39.22 |
| 2 | Health | 2.48 | 3.16 | 17.27 | 1241.99 |
| 2 | List models | 5.21 | 8.02 | 8.46 | 736.46 |
| 2 | Predict | 94.39 | 121.56 | 156.50 | 40.47 |
| 3 | Health | 3.12 | 4.38 | 20.98 | 1018.80 |
| 3 | List models | 5.06 | 7.04 | 9.28 | 768.97 |
| 3 | Predict | 94.92 | 125.99 | 138.72 | 40.31 |

| Run | Classifier CPU seconds | Classifier peak MiB |
|---|---:|---:|
| 1 | 12.208 | 942.66 |
| 2 | 12.250 | 943.10 |
| 3 | 12.220 | 957.21 |

## Repeat the workload

1. Use a local AMD Ryzen 7 3800X host with 16 logical CPUs. Start a fresh
   [Keycloak test stack](../../tests/integration/test_keycloak_stack.py) for each
   run. Check that health reports CPU and zero GPUs. Use an isolated service token
   and trust only the stack's nginx certificate in the Java client.
2. Generate eight 224×224 RGB JPEGs with
   [the integration fixture](../../apps/api/tests/integration/conftest.py)
   `_make_test_jpeg` and seeds 42 through 49. Cycle through them in order.
3. Use a fresh Java 23 process per stack, one shared generated API client and
   Spring's SimpleClientHttpRequestFactory with the HealthScanAI defaults of 5 s
   to connect and 60 s to read. Supply the bearer token before measurement.
   The full Spring application and token acquisition are outside the timed calls.
4. Exercise GET /health, GET /api/v1/models and POST /api/v1/predict in that order.
   Run one warmup then 100 calls per route on four workers. For prediction use
   the default model, no user session and `save_to_history=false`. Require a
   non-null result, confidence in [0, 1] and probabilities summing to one within 0.001.
5. Time each call on the worker using System.nanoTime, including deserialization
   and prediction validation. Sort the 100 durations and take the 50th, 95th and
   99th. Divide 100 by wall seconds from submission through completion.
6. Read the classifier container's cgroup v2 cpu.stat usage_usec before and after
   the Java process and memory.peak after it exits. CPU includes JVM launch time
   spent by the server on background work, warmups and probe overhead. Peak
   includes classifier startup. Neither counter measures the Java process itself.

## Interpretation

The original Python run used the classifier default of saving history. With
history disabled, a separate 100-prediction Python run measured p95 of 118.95 ms
and 40.96 calls/s. Its latency stops at response receipt. Use the same Java timing
boundary for both transports when deciding whether to adopt gRPC.

The temporary measurement driver exercised the generated HTTP client directly.
The next comparison needs a repeatable driver for both protocols, explicit
performance gates and coverage of the other 14 unary operations and two streams.
