/** Browser entry point for the generated Angular client and the queue. */
import "@angular/compiler";
export { HttpClient, provideHttpClient } from "@angular/common/http";
export { createApplication } from "@angular/platform-browser";
export { firstValueFrom, timeout } from "rxjs";
export { PredictionsService } from "../../sdk/typescript/src/api/predictions.service";
export { empty, reduce, submit } from "./batch.mts";
