# TypeScript client

`sdk/typescript` is an Angular client for the API, generated from `apps/api/openapi.json`
([ADR 17](adr/0017-generate-an-angular-client-and-remove-the-api-aliases.md)). Never edit
`sdk/typescript/src`; change the backend, run `make openapi` and `make sdk`, and commit the result.

| Command | Does |
|---|---|
| `make openapi` | Writes the spec from the app |
| `make sdk` | Regenerates the client from the spec (needs Docker) |
| `make sdk-check` | Fails if the committed client is not what the spec generates |
| `make sdk-build` | Installs the pinned packages and compiles the client with `ngc` (needs Node) |
| `make api-breaking` | Fails if the spec breaks clients of `origin/main`'s spec (needs Docker) |

## Use

```ts
import { ModelsService } from '@img-classifier/api-client';

constructor(private readonly models: ModelsService) {}

models.listModels().subscribe((response) => console.log(response.models));
```

Each tag is a service (`ModelsService`, `PredictionsService`, `HistoryService`, `TrainingService`,
`DatasetsService`, `AnalyticsService`), each operation a method named after its handler, and each
schema an interface. Errors arrive as `HttpErrorResponse` whose `error` is a `Problem`
([ADR 14](adr/0014-send-errors-as-problem-json.md)). Lists return `next_cursor`; pass it back as
`cursor`.

Every request needs a Keycloak access token: add an `HttpInterceptor` that sets
`Authorization: Bearer`. Set the base URL with `provideApi('https://host')`.

## Breaking changes

CI compares the spec with `origin/main`'s and fails on a change that breaks existing clients: a
removed path, a new required field, a narrowed type. There is no ignore list. Put such a change in a
new `/api/v2` prefix and keep `v1` for a stated window.
