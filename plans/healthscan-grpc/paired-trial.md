# Paired Java transport measurements

Four fresh local CPU stacks ran both transports, alternating which ran first.
Each used the same eight synthetic images, four workers and 100 measured calls
per operation after one warmup, following the [HTTP method](http-baseline.md).
Both clients disabled prediction history. The clients completed all 1,600 calls.
The gRPC client also received NOT_FOUND on an unknown download in each stack.

The HTTP client used HealthScanAI's generated SDK at `ebdc0b8` through nginx.
The gRPC Java 1.76.0 client used the generated blocking stub and direct mTLS with
a 60-second per-call deadline. Both supplied the same Keycloak service identity.
HTTP health is public, while gRPC health verifies the token. The comparison
includes these routing and authentication differences.

## Health

| Stack | First | HTTP p95 ms | gRPC p95 ms | HTTP calls/s | gRPC calls/s |
|---|---|---:|---:|---:|---:|
| 1 | HTTP | 14.61 | 6.52 | 467.96 | 1165.56 |
| 2 | gRPC | 4.89 | 4.87 | 984.35 | 1221.16 |
| 3 | HTTP | 4.73 | 4.73 | 996.12 | 1180.07 |
| 4 | gRPC | 5.05 | 9.37 | 803.15 | 785.96 |
| Median | | 4.97 | 5.70 | 893.75 | 1172.82 |

## Predict

| Stack | First | HTTP p95 ms | gRPC p95 ms | HTTP calls/s | gRPC calls/s |
|---|---|---:|---:|---:|---:|
| 1 | HTTP | 217.52 | 130.74 | 30.10 | 37.21 |
| 2 | gRPC | 163.99 | 193.50 | 34.00 | 33.55 |
| 3 | HTTP | 117.44 | 120.74 | 40.28 | 41.74 |
| 4 | gRPC | 180.81 | 170.57 | 29.29 | 29.43 |
| Median | | 172.40 | 150.66 | 32.05 | 35.38 |

## Limits

This is an exploratory run using temporary Java drivers. Prediction p95 improved on
two stacks and regressed on two. Run order, host load and shared caches can affect
the measurements. The container's memory peak was cumulative across both clients,
so it cannot determine per-transport memory regressions.

Earlier unpaired gRPC runs produced prediction p95 values of 118.67, 278.14 and
278.43 ms. That variation prompted the paired test. Do not decide the cutover from
these results alone. Repeat with sustained traffic and the actual HealthScanAI
application, and verify the remaining operations and streams.
