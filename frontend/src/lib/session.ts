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
async function request<T>(path: AuthPath, options: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    ...options,
  });
  if (!response.ok) throw new ApiError(response.status);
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
    if (location.pathname === "/") location.replace("/sign-in");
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
export async function login(credentials: Schema["LoginRequest"]) {
  await locked(async () => {
    const token = await submit("/auth/login", credentials);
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
