import { lazy, StrictMode, Suspense, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { cache } from "./lib/session";
import { Forgot, SetPassword, SignIn, Unavailable } from "./auth";
const Shell = lazy(() => import("./shell").then((m) => ({ default: m.Shell })));
import { CompanySignIn } from "./sso";
import { DemoSignIn } from "./demo";
import { Appearance } from "./components/layout";
import { Skeleton } from "./components/ui";
import "./index.css";

const Design = import.meta.env.DEV ? lazy(() => import("./design")) : null;
const resetPath = "/auth/password-reset";
function App({ reset }: { reset?: string }) {
  const [dark, setDark] = useState(
    () => matchMedia("(prefers-color-scheme: dark)").matches,
  );
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }, [dark]);
  return (
    <Appearance.Provider value={{ dark, toggle: () => setDark(!dark) }}>
      <Suspense fallback={<Skeleton />}>
        <Routes>
          <Route path="/" element={<Shell />} />
          <Route path="/administration/:page" element={<Shell />} />
          <Route path="/documents" element={<Shell />} />
          <Route path="/sign-in" element={<SignIn demo={<DemoSignIn />} />} />
          <Route path="/sso" element={<CompanySignIn step="start" />} />
          <Route path="/sso/finish" element={<CompanySignIn step="finish" />} />
          <Route path="/sso/error" element={<CompanySignIn step="error" />} />
          <Route path="/forgot-password" element={<Forgot />} />
          <Route path="/accept-invite" element={<SetPassword invite />} />
          <Route path={resetPath} element={<SetPassword token={reset} />} />
          <Route path="/no-access" element={<Unavailable denied />} />
          {Design && (
            <Route
              path="/design"
              element={
                <Suspense fallback={<Skeleton />}>
                  <Design />
                </Suspense>
              }
            />
          )}
          <Route path="*" element={<Unavailable />} />
        </Routes>
      </Suspense>
    </Appearance.Provider>
  );
}
function mount() {
  const token =
    location.pathname === resetPath ? location.hash.slice(1) : undefined;
  if (token) history.replaceState(null, "", resetPath);
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <QueryClientProvider client={cache}>
        <BrowserRouter>
          <App reset={token} />
        </BrowserRouter>
      </QueryClientProvider>
    </StrictMode>,
  );
}
mount();
