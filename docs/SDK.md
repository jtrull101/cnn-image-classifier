# TypeScript client

`sdk/typescript` is an Angular client for the API, generated from `apps/api/openapi.json`
([ADR 17](adr/0017-generate-an-angular-client-and-remove-the-api-aliases.md)). Never edit
`sdk/typescript/src`; change the backend, run `make openapi` and `make sdk`, and commit the result.

| Command | Does |
|---|---|
| `make openapi` | Writes the spec from the app |
| `make sdk` | Regenerates the client from the spec (needs Docker) |
| `make sdk-check` | Fails if the committed client is not what the spec generates |
| `make sdk-build` | Installs the pinned packages and compiles the distributable into `sdk/typescript/dist` with `ngc` (needs Node) |
| `make api-breaking` | Fails if the spec breaks clients of `origin/main`'s spec (needs Docker) |

## Use

```ts
import { ModelsService } from '@jtrull101/api-client';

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

## Install

The package is on GitHub Packages, which needs a token with `read:packages` even for a public
package. In the consuming project's `.npmrc`:

```
@jtrull101:registry=https://npm.pkg.github.com
//npm.pkg.github.com/:_authToken=${NODE_AUTH_TOKEN}
```

Then `npm install @jtrull101/api-client@<version>`. The scope has to be the repository owner's, which
is why the package is not `@img-classifier/...`.

## Release

1. Change `version` in `sdk/typescript/package.json` and commit it (a new spec release is a new version;
   a removed or narrowed API is a new major).
2. Tag the merged commit and push the tag:

   ```fish
   git tag sdk-v0.3.0 origin/main
   git push origin sdk-v0.3.0
   ```

`publish-sdk.yml` refuses a tag that does not name the manifest version (`scripts/check_sdk_tag.sh`),
checks the client is what the spec generates, compiles it and runs `npm publish`. A published
version cannot be replaced; fix forward with the next one.

## Breaking changes

CI compares the spec with `origin/main`'s and fails on a change that breaks existing clients: a
removed path, a new required field, a narrowed type. There is no ignore list. Put such a change in a
new `/api/v2` prefix and keep `v1` for a stated window.
