import { beforeEach, test, expect, vi } from "vitest";
import { ask, cache, identity, login, logout, refresh } from "@/lib/session";

const details = {
  email: "alex@example.test",
  company_slug: "acme",
  password: crypto.randomUUID(),
};
const proof = crypto.randomUUID();
const token = () =>
  Response.json({ access_token: crypto.randomUUID(), expires_in: 900 });
beforeEach(() => {
  cache.clear();
  vi.spyOn(document, "cookie", "get").mockReturnValue(
    "__Host-rag-csrf=" + proof,
  );
});
test("concurrent refreshes share one request and logout clears the cache", async () => {
  const send = vi
    .fn()
    .mockResolvedValueOnce(token())
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", send);
  await Promise.all([refresh(), refresh(), refresh()]);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send.mock.calls[0][0]).toBe("/auth/refresh");
  expect(send.mock.calls[0][1].headers["X-CSRF-Token"] === proof).toBe(true);
  cache.setQueryData(["prior"], true);
  await logout();
  expect(send.mock.calls[1][0]).toBe("/auth/logout");
  expect(send.mock.calls[1][1].headers["X-CSRF-Token"] === proof).toBe(true);
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
});
test("login clears old data and an expired bearer is refreshed only once", async () => {
  const send = vi
    .fn()
    .mockResolvedValueOnce(token())
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(token())
    .mockResolvedValueOnce(
      Response.json({ user_id: "new", tenant_id: "company" }),
    );
  vi.stubGlobal("fetch", send);
  cache.setQueryData(["prior"], true);
  await login(details);
  expect(cache.getQueryData(["prior"])).toBeUndefined();
  expect((await identity())?.user_id).toBe("new");
  expect(send.mock.calls.map((c) => c[0])).toEqual([
    "/auth/login",
    "/auth/me",
    "/auth/refresh",
    "/auth/me",
  ]);
  expect(
    send.mock.calls[1][1].headers.Authorization !==
      send.mock.calls[3][1].headers.Authorization,
  ).toBe(true);
  expect(localStorage.length + sessionStorage.length).toBe(0);
});
test("a switch of tenant clears the cache before showing data", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(token())
      .mockResolvedValueOnce(
        Response.json({ user_id: "reader", tenant_id: "new" }),
      ),
  );
  await login(details);
  cache.setQueryData(["identity"], { user_id: "reader", tenant_id: "old" });
  cache.setQueryData(["old"], true);
  expect(await identity()).toBeNull();
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
});
test("sign out everywhere requests a current bearer and clears data", async () => {
  const send = vi
    .fn()
    .mockResolvedValueOnce(token())
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", send);
  cache.setQueryData(["prior"], true);
  await logout(true);
  expect(send.mock.calls.map((c) => c[0])).toEqual([
    "/auth/refresh",
    "/auth/logout-everywhere",
  ]);
  expect(
    send.mock.calls[1][1].headers.Authorization.startsWith("Bearer "),
  ).toBe(true);
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
});
test("without a CSRF cookie a refresh fails closed", async () => {
  vi.spyOn(document, "cookie", "get").mockReturnValue("");
  const send = vi.fn();
  vi.stubGlobal("fetch", send);
  await expect(refresh()).rejects.toMatchObject({ status: 401 });
  expect(send).not.toHaveBeenCalled();
});

test.each([true, false])(
  "only replay Ask for the original account (same=%s)",
  async (same) => {
    const send = vi
      .fn()
      .mockResolvedValueOnce(token())
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(token())
      .mockResolvedValueOnce(
        Response.json({ user_id: same ? "reader" : "other", tenant_id: "one" }),
      )
      .mockResolvedValueOnce(Response.json({ passages: [], citations: [] }));
    vi.stubGlobal("fetch", send);
    await login(details);
    cache.setQueryData(["identity"], { user_id: "reader", tenant_id: "one" });
    const pending = ask("Example", new AbortController().signal, vi.fn());
    if (same) await expect(pending).resolves.toMatchObject({ passages: [] });
    else await expect(pending).rejects.toMatchObject({ status: 401 });
    expect(send.mock.calls.map(([url]) => url)).toEqual([
      "/auth/login",
      "/rag/query",
      "/auth/refresh",
      "/auth/me",
      ...(same ? ["/rag/query"] : []),
    ]);
    expect(JSON.parse(send.mock.calls[1][1].body)).toEqual({
      query: "Example",
    });
  },
);

test("a cancelled Ask cannot return a late result or populate the cache", async () => {
  const controller = new AbortController();
  const stream = new Response(
    '{"stage":"generating"}\n{"passages":[],"citations":[]}\n',
    {
      headers: { "Content-Type": "application/x-ndjson" },
    },
  );
  const send = vi
    .fn()
    .mockResolvedValueOnce(token())
    .mockResolvedValueOnce(stream);
  vi.stubGlobal("fetch", send);
  await login(details);
  const ready = vi.fn(() => controller.abort());
  await expect(ask("Example", controller.signal, ready)).rejects.toMatchObject({
    name: "AbortError",
  });
  expect(ready).toHaveBeenCalledOnce();
  expect(send.mock.calls[1][1].signal).toBe(controller.signal);
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
});
