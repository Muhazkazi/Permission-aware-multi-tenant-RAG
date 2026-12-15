import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, CircleAlert, LoaderCircle, Users } from "lucide-react";
import { Button, Select } from "./components/ui";
import { demoLogin } from "./lib/session";

export function DemoSignIn() {
  const navigate = useNavigate();
  const [preset, setPreset] = useState("");
  const presets = useQuery({
    queryKey: ["demo-personas"],
    gcTime: 0,
    queryFn: async ({ signal }) => {
      const response = await fetch("/health", { signal, cache: "no-store" });
      if (!response.ok) return null;
      const health: { demo_personas?: Record<string, string> } =
        await response.json();
      return health.demo_personas ?? null;
    },
  });
  const login = useMutation({
    mutationFn: demoLogin,
    onSuccess: () => navigate("/", { replace: true }),
  });
  if (!presets.data) return null;
  return (
    <section
      className="demo-picker grid gap-3 rounded-card border border-primary/25 bg-primary/5 p-3 sm:p-4"
      aria-label="Sample accounts"
    >
      <div className="flex items-center justify-between gap-1 flex-wrap">
        <label
          htmlFor="demo-account"
          className="inline-flex gap-2 items-center font-semibold"
        >
          <Users className="text-primary" aria-hidden />
          Demo account
        </label>
        <p className="text-muted text-xs" id="demo-hint">
          Use fictional data only.
        </p>
      </div>
      <div className="grid sm:grid-cols-[minmax(0,1fr)_auto] gap-2">
        <Select
          id="demo-account"
          aria-describedby="demo-hint"
          value={preset}
          onChange={(e) => {
            setPreset(e.target.value);
            login.reset();
          }}
          disabled={login.isPending}
        >
          <option value="">Choose a persona</option>
          {Object.entries(presets.data).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </Select>
        <Button
          className="min-h-11 whitespace-nowrap px-3 text-primary hover:text-primary"
          variant="outline"
          disabled={!preset || login.isPending}
          onClick={() => login.mutate(preset)}
        >
          {login.isPending ? (
            <>
              <LoaderCircle className="motion-safe:animate-spin" aria-hidden />
              Signing in…
            </>
          ) : (
            <>
              Try demo <ArrowRight aria-hidden />
            </>
          )}
        </Button>
      </div>
      {login.isError && (
        <p role="alert" className="flex gap-2 items-start text-danger">
          <CircleAlert className="mt-0.5" aria-hidden />
          This sample account is unavailable. Try again later.
        </p>
      )}
    </section>
  );
}
