import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./api";

export function Login({ onDone }: { onDone: (operator: string) => void }) {
  const [operator, setOperator] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api<{ operator: string }>("/api/desk/login", { operator, password }),
    onSuccess: (data) => onDone(data.operator),
  });
  return (
    <main className="grid min-h-dvh place-items-center bg-gradient-to-b from-[#fbfaf7] to-[#f1efe8] px-4">
      <div className="rise w-full max-w-80">
        <p className="text-section font-semibold tracking-[0.16em]">DELLIVERY</p>
        <p className="eyebrow">Rescue OS</p>
        <h1 className="mt-10 text-page font-semibold tracking-[-0.022em]">Sign in to the desk</h1>
        <p className="mt-1 text-stone">Recover failed deliveries before they return.</p>
        <form className="mt-6 grid gap-4" onSubmit={(event) => { event.preventDefault(); login.mutate(); }}>
          <label className="label grid gap-1.5">Your name
            <input className="field h-10" value={operator} onChange={(e) => setOperator(e.target.value)} required maxLength={40} autoComplete="username" />
          </label>
          <label className="label grid gap-1.5">Desk password
            <input className="field h-10" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
          </label>
          {login.error && <p role="alert" className="text-bad">{login.error.message}</p>}
          <button className="btn-main h-10" disabled={login.isPending}>{login.isPending ? "Signing in…" : "Sign in"}</button>
        </form>
      </div>
    </main>
  );
}
