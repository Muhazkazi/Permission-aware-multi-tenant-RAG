import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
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
    <section className="stack gap-2 border-b pb-5" aria-label="Sample accounts">
      <label htmlFor="demo-account" className="font-medium">
        Demo account
      </label>
      <div className="grid sm:grid-cols-[minmax(0,1fr)_auto] gap-2">
        <Select
          id="demo-account"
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
          className="min-h-11 whitespace-nowrap"
          variant="outline"
          disabled={!preset || login.isPending}
          onClick={() => login.mutate(preset)}
        >
          {login.isPending ? "Signing in…" : "Try demo"}
        </Button>
      </div>
      <p className="text-muted text-xs">Use fictional data only.</p>
      {login.isError && (
        <p role="alert" className="text-danger">
          This sample account is unavailable. Try again later.
        </p>
      )}
    </section>
  );
}
