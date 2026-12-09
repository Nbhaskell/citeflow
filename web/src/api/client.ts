import type { components } from "./schema";

type Schemas = components["schemas"];
export type Status = Schemas["Status"];
export type User = Schemas["UserOut"];
export type TaskSummary = Schemas["TaskSummary"];
export type TaskDetail = Schemas["TaskDetail"];
export type TaskOut = Schemas["TaskOut"];
export type Approval = Schemas["ApprovalOut"];
export type Run = Schemas["RunOut"];
export type Step = Schemas["StepOut"];
export type Evidence = Schemas["EvidenceOut"];
export type Finding = Schemas["FindingOut"];
export type ExportOut = Schemas["ExportOut"];
export type Metrics = Schemas["Metrics"];
export type RunStarted = Schemas["RunStarted"];
export type Decision = Schemas["Decision"];

/** Every refusal from the API has one shape: a code, a message for a person, a request id. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string | null;

  constructor(
    message: string,
    code: string,
    status = 0,
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}

export const UNREACHABLE = "unreachable";
/** Sent on window when the API says the session ended, so the app can show the login. */
export const SESSION_ENDED = "citeflow:session-ended";

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, { credentials: "same-origin", ...init });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError(
      "Cannot reach CiteFlow. Start it with: python -m citeflow",
      UNREACHABLE,
    );
  }
  if (response.ok) return response;
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    /* not JSON: fall through to the plain message */
  }
  const error = (body as { error?: Record<string, unknown> } | null)?.error;
  const code = typeof error?.code === "string" ? error.code : "http_error";
  if (response.status === 401 && code === "not_logged_in") {
    window.dispatchEvent(new Event(SESSION_ENDED));
  }
  throw new ApiError(
    typeof error?.message === "string"
      ? error.message
      : `The API answered with status ${response.status}.`,
    code,
    response.status,
    typeof error?.request_id === "string"
      ? error.request_id
      : response.headers.get("x-request-id"),
  );
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return json<T>(path, {
    method: "POST",
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const api = {
  status: (signal?: AbortSignal) => json<Status>("/api/status", { signal }),
  me: (signal?: AbortSignal) => json<User>("/api/auth/me", { signal }),
  login: (username: string, password: string) =>
    post<User>("/api/auth/login", { username, password }),
  logout: () => send("/api/auth/logout", { method: "POST" }),
  tasks: (status: string | undefined, signal?: AbortSignal) =>
    json<TaskSummary[]>(
      `/api/tasks${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      {
        signal,
      },
    ),
  task: (id: number, signal?: AbortSignal) =>
    json<TaskDetail>(`/api/tasks/${id}`, { signal }),
  run: (id: number) => post<RunStarted>(`/api/tasks/${id}/run`),
  close: (id: number) => post<TaskOut>(`/api/tasks/${id}/close`),
  decide: (approvalId: number, decision: Decision) =>
    post<Approval>(`/api/approvals/${approvalId}`, decision),
  exports: (signal?: AbortSignal) =>
    json<ExportOut[]>("/api/exports", { signal }),
  /** The CSV as a file to save, and the export id from the response header. */
  createExport: async (): Promise<{
    file: Blob;
    name: string;
    entries: number;
  }> => {
    const response = await send("/api/exports", { method: "POST" });
    const id = response.headers.get("x-export-id") ?? "new";
    const file = await response.blob();
    // One header row; cells never hold a line break (control characters are removed).
    const entries =
      (await file.text()).split(/\r?\n/).filter(Boolean).length - 1;
    return { file, name: `citeflow-export-${id}.csv`, entries };
  },
  metrics: (signal?: AbortSignal) => json<Metrics>("/api/metrics", { signal }),
};

/** The message for a person, with the request id when there is one. */
export function describe(error: ApiError): string {
  return error.requestId
    ? `${error.message} (request ${error.requestId})`
    : error.message;
}
