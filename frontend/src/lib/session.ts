import { QueryClient } from "@tanstack/react-query";
import type { components, paths } from "./api";

export type Schema = components["schemas"];
type AuthPath = Extract<keyof paths, `/auth/${string}`>;
type Body<P extends AuthPath> = paths[P]["post"] extends {
  requestBody: { content: { "application/json": infer T } };
}
  ? T
  : never;
type Output<P extends AuthPath> = paths[P]["post"] extends {
  responses: { 200: { content: { "application/json": infer T } } };
}
  ? T
  : void;

export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});
let access: string | undefined;
let epoch = 0;
let refreshing: Promise<void> | undefined;
const channel =
  typeof BroadcastChannel === "function"
    ? new BroadcastChannel("folio-session")
    : null;

export class ApiError extends Error {
  constructor(readonly status: number) {
    super("Request failed");
  }
}
export type ReportPath = `/admin/${string}` | `/audit/${string}`;
type DocumentPath = `/documents/${string}` | `/admin/documents/${string}`;
async function send(
  path:
    | AuthPath
    | "/auth/demo/login"
    | "/feedback"
    | "/rag/query"
    | DocumentPath
    | ReportPath,
  options: RequestInit,
) {
  const response = await fetch(path, {
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    ...options,
  });
  if (!response.ok) throw new ApiError(response.status);
  return response;
}
async function request<T>(
  path: AuthPath | "/auth/demo/login",
  options: RequestInit,
): Promise<T> {
  const response = await send(path, options);
  return response.status === 204 ? (undefined as T) : response.json();
}

export function submit<P extends AuthPath>(path: P, body: Body<P>) {
  return request<Output<P>>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
function csrf() {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith("__Host-rag-csrf="))
    ?.split("=")[1];
}
async function locked(task: () => Promise<void>): Promise<void> {
  // Browser tabs share one rotating cookie. Read it only after acquiring the lock.
  if (navigator.locks) await navigator.locks.request("folio-cookie", task);
  else await task();
}
function clear() {
  epoch++;
  access = undefined;
  cache.clear();
}
if (channel)
  channel.onmessage = () => {
    clear();
    if (
      location.pathname.startsWith("/administration/") ||
      location.pathname === "/" ||
      /^\/documents\/?$/.test(location.pathname)
    )
      location.replace("/sign-in");
  };
function rotate(path: "/auth/refresh" | "/auth/logout") {
  const proof = csrf();
  if (!proof) throw new ApiError(401);
  return request<Schema["TokenResponse"]>(path, {
    method: "POST",
    headers: { "X-CSRF-Token": proof },
  });
}
export function refresh() {
  if (!refreshing) {
    const start = epoch;
    refreshing = locked(async () => {
      if (start !== epoch) throw new ApiError(401);
      const token = await rotate("/auth/refresh");
      if (start !== epoch) throw new ApiError(401);
      access = token.access_token;
    }).finally(() => {
      refreshing = undefined;
    });
  }
  return refreshing;
}
export function login(credentials: Schema["LoginRequest"]) {
  return beginSession(() => submit("/auth/login", credentials));
}
export function finishSSO(code?: string) {
  return beginSession(() => submit("/auth/sso/finish", { code }));
}
export function demoLogin(preset: string) {
  return beginSession(() =>
    request<Schema["TokenResponse"]>("/auth/demo/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset }),
    }),
  );
}
function beginSession(signIn: () => Promise<Schema["TokenResponse"]>) {
  return locked(async () => {
    const token = await signIn();
    clear();
    access = token.access_token;
    channel?.postMessage("changed");
  });
}
export async function logout(everywhere = false) {
  clear();
  const start = epoch;
  await locked(async () => {
    if (start !== epoch) throw new ApiError(401);
    if (everywhere) {
      // Use a fresh bearer even if the tab was idle past access-token expiry.
      const token = await rotate("/auth/refresh");
      await request("/auth/logout-everywhere", {
        method: "POST",
        headers: { Authorization: "Bearer " + token.access_token },
      });
    } else {
      try {
        await rotate("/auth/logout");
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) throw error;
      }
    }
    channel?.postMessage("changed");
  });
}

export async function identity() {
  const start = epoch;
  const current = () =>
    request<Schema["IdentityResponse"]>("/auth/me", {
      headers: { Authorization: "Bearer " + access },
    });
  try {
    if (!access) await refresh();
    let user;
    try {
      user = await current();
    } catch (error) {
      if (
        !(error instanceof ApiError && error.status === 401) ||
        start !== epoch
      )
        throw error;
      await refresh();
      user = await current();
    }
    if (start !== epoch) throw new ApiError(401);
    const last = cache.getQueryData<Schema["IdentityResponse"]>(["identity"]);
    if (
      last &&
      (last.tenant_id !== user.tenant_id || last.user_id !== user.user_id)
    ) {
      // Also unmount the workspace when Ask checked identity outside useQuery.
      cache.setQueryData(["identity"], null);
      clear();
      return null;
    }
    return user;
  } catch (error) {
    if (start !== epoch) return null;
    if (
      error instanceof ApiError &&
      (error.status === 401 || error.status === 403)
    ) {
      access = undefined;
      cache.removeQueries({ predicate: (q) => q.queryKey[0] !== "identity" });
      cache.getMutationCache().clear();
      return null;
    }
    throw error;
  }
}

// Never replay a question under a different account, even if /auth/me failed
// after a successful cookie rotation.
async function verifyForReplay(start: number) {
  try {
    if (!(await identity())) throw new ApiError(401);
  } catch (error) {
    if (epoch === start) access = undefined;
    throw error;
  }
}

async function readAnswer(response: Response, onGenerating: () => void) {
  let result: Schema["RagResponse"];
  if (
    response.headers.get("Content-Type")?.startsWith("application/x-ndjson")
  ) {
    // The server starts this response only after the retrieval audit commits.
    onGenerating();
    const [progress, data] = (await response.text()).split("\n");
    if (JSON.parse(progress).stage !== "generating") throw new ApiError(503);
    result = JSON.parse(data);
  } else {
    result = await response.json();
  }
  if (!Array.isArray(result.passages) || !Array.isArray(result.citations))
    throw new ApiError(503);
  return result;
}

export async function ask(
  query: string,
  signal: AbortSignal,
  onGenerating: () => void,
): Promise<Schema["RagResponse"]> {
  return authenticated(
    "/rag/query",
    {
      method: "POST",
      signal,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/x-ndjson",
      },
      body: JSON.stringify({ query }),
    },
    (response) => readAnswer(response, onGenerating),
  );
}

export function documentRequest<T>(
  path: DocumentPath,
  options: RequestInit = {},
) {
  return authenticated<T>(path, options, (response) => response.json());
}

export function adminRequest<T>(path: ReportPath, options: RequestInit = {}) {
  return authenticated<T>(path, options, async (response) =>
    response.status === 204 ? undefined : response.json(),
  );
}

export function downloadReport(path: ReportPath) {
  return authenticated(path, {}, (response) => response.blob());
}

export function sendFeedback(
  data: Schema["Rating"] | Schema["ProductFeedback"],
) {
  return authenticated(
    "/feedback",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    },
    async () => {},
  );
}

async function authenticated<T>(
  path: DocumentPath | ReportPath | "/rag/query" | "/feedback",
  options: RequestInit,
  read: (response: Response) => Promise<T>,
): Promise<T> {
  const start = epoch;
  const initial = access;
  const { signal } = options;
  const perform = () => {
    signal?.throwIfAborted();
    if (epoch !== start || !access) throw new ApiError(401);
    return send(path, {
      ...options,
      headers: { ...options.headers, Authorization: "Bearer " + access },
    });
  };
  try {
    let response;
    try {
      response = await perform();
    } catch (error) {
      if (
        !(error instanceof ApiError && error.status === 401) ||
        epoch !== start
      )
        throw error;
      signal?.throwIfAborted();
      if (access === initial) access = undefined;
      await verifyForReplay(start);
      response = await perform();
    }
    const result = await read(response);
    signal?.throwIfAborted();
    if (epoch !== start) throw new ApiError(401);
    return result;
  } catch (error) {
    if (
      epoch === start &&
      error instanceof ApiError &&
      (error.status === 401 || (path === "/rag/query" && error.status === 403))
    ) {
      access = undefined;
      cache.setQueryData(["identity"], null);
    }
    throw error;
  }
}
