# 23. Trial gRPC in the API process

## Status

Proposed. The HealthScanAI production client still uses HTTP and SSE.

## Context

HealthScanAI calls 17 classifier operations and follows two job streams. A second
process would need another model allocation and would not share the live job queues.
The HTTP and browser contracts must continue working during the trial.

## Decision

Run an optional gRPC listener in the FastAPI lifespan on the same event loop. Reuse
the model manager, prediction function, download subscriptions, Keycloak verifier
and telemetry providers. The listener serves only three methods in this first trial.

| Method | Behavior |
|---|---|
| GetHealth | Read the same snapshot as HTTP health, with authentication required |
| Predict | Classify an encoded image with an optional model name and no history writes |
| WatchDownload | Send the current job, then changes until completion, failure or cancellation |

Generate both clients from versioned Protobuf. Keep HTTP clients independent.
Do not automatically replay failed RPCs over HTTP.

## Consequences

The service still needs a single worker. A configured listener that cannot bind
or load credentials fails startup. During shutdown the API allows up to five seconds
for pending RPCs to drain. Both transports share inference capacity. The deployment
must manage client and server certificates. Before cutover, implement and verify
the other 16 operations and run HealthScanAI with classifier HTTP access blocked.
