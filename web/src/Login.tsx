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
    <form className="panel mx-auto mt-16 grid w-72 gap-3 p-4" onSubmit={(event) => { event.preventDefault(); login.mutate(); }}>
      <h1 className="font-semibold">Dellivery Rescue desk</h1>
      <label className="grid gap-1">Your name
        <input className="field" value={operator} onChange={(e) => setOperator(e.target.value)} required maxLength={40} autoComplete="username" />
      </label>
      <label className="grid gap-1">Desk password
        <input className="field" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
      </label>
      {login.error && <p role="alert" className="text-red-700">{login.error.message}</p>}
      <button className="btn-main" disabled={login.isPending}>{login.isPending ? "Signing in…" : "Sign in"}</button>
    </form>
  );
}
