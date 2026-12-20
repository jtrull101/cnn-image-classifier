import type { BatchPredictionResponse } from "../../sdk/typescript/src/model/batchPredictionResponse";

const limit = 100;
type Selection = { readonly files: readonly File[] };
type Running = Selection & { readonly phase: "running" };
type Accounted =
  | { readonly type: "error"; readonly message: string }
  | {
      readonly type: "prediction";
      readonly label: string;
      readonly confidence: number;
      readonly model: string;
    };
type Failure = "network" | "timeout" | "response" | "capacity";
export type Queue =
  | Running
  | (Selection &
      (
        | { readonly phase: "editing" }
        | { readonly phase: "failed"; readonly reason: Failure }
        | {
            readonly phase: "complete";
            readonly outcomes: readonly Accounted[];
          }
      ));
type Event =
  | { readonly type: "add"; readonly files: readonly File[] }
  | { readonly type: "remove"; readonly index: number }
  | { readonly type: "submit" }
  | { readonly type: "clear" }
  | {
      readonly type: "finish";
      readonly request: Running;
      readonly response: BatchPredictionResponse;
    }
  | {
      readonly type: "fail";
      readonly request: Running;
      readonly reason: Failure;
    };

export const empty: Queue = { phase: "editing", files: [] };

/** Keep local filenames out of requests even when two files share a name. */
function key(index: number): string {
  return `image-${index}`;
}

/** Prepare fresh multipart files for the generated SDK at the network boundary. */
export function uploads(request: Running): File[] {
  return request.files.map(
    (file, index) => new File([file], key(index), { type: file.type }),
  );
}

/** Accept exactly one result or error per position, regardless of response ordering. */
function reconcile(
  files: readonly File[],
  response: BatchPredictionResponse,
): Queue {
  const invalid = { phase: "failed", files, reason: "response" } as const;
  const { results, errors, successful, failed, total } = response;
  if (
    total !== files.length ||
    successful !== results.length ||
    failed !== errors.length ||
    successful + failed !== total
  )
    return invalid;

  const byName = new Map<string | null, Accounted>();
  for (const { filename, prediction } of results) {
    byName.set(filename, {
      type: "prediction",
      label: prediction.class_name,
      confidence: prediction.confidence,
      model: prediction.model_name,
    });
  }
  for (const { filename, error } of errors) {
    byName.set(filename, { type: "error", message: error });
  }
  const outcomes: Accounted[] = [];
  for (const index of files.keys()) {
    const outcome = byName.get(key(index));
    if (!outcome) return invalid;
    outcomes.push(outcome);
  }
  return { phase: "complete", files, outcomes };
}

/** The running snapshot identifies a single submission, including after a retry. */
export function reduce(state: Queue, event: Event): Queue {
  const { files } = state;
  if (event.type === "finish" || event.type === "fail") {
    if (event.request !== state) return state;
    return event.type === "finish"
      ? reconcile(files, event.response)
      : { phase: "failed", files, reason: event.reason };
  }
  if (state.phase === "running") return state;
  if (event.type === "clear") return empty;
  if (state.phase === "complete") return state;
  switch (event.type) {
    case "add":
      return files.length + event.files.length > limit
        ? { phase: "failed", files, reason: "capacity" }
        : { phase: "editing", files: [...files, ...event.files] };
    case "submit":
      return files.length ? { phase: "running", files } : state;
    case "remove":
      if (!Object.hasOwn(files, event.index)) return state;
      return files.length === 1
        ? empty
        : { phase: "editing", files: files.toSpliced(event.index, 1) };
  }
}

type Send = (
  files: File[],
  model: undefined,
  history: false,
) => Promise<BatchPredictionResponse>;

/** Publish the in-flight state before starting I/O, and reconcile only its own response. */
export async function submit(
  current: Queue,
  publish: (state: Queue) => void,
  send: Send,
): Promise<void> {
  const request = reduce(current, { type: "submit" });
  if (request === current || request.phase !== "running") return;
  publish(request);
  try {
    const response = await send(uploads(request), undefined, false);
    publish(reduce(request, { type: "finish", request, response }));
  } catch (error) {
    const reason =
      error instanceof Error && error.name === "TimeoutError"
        ? "timeout"
        : "network";
    publish(reduce(request, { type: "fail", request, reason }));
  }
}
