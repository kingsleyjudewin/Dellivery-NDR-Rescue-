import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Call } from "./Call";
import { time } from "./labels";

type Line = { sender: string; text: string; at: string };

/** A new id per message; a retry of the same message keeps it, so it is handled once. */
const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export function Chat({ token }: { token: string }) {
  const client = useQueryClient();
  const path = `/api/chat/${token}`;
  const found = useQuery({ queryKey: ["chat", token], queryFn: () => api<{ messages: Line[]; ringing?: boolean; can_call?: boolean }>(path), refetchInterval: 3000 });
  const [text, setText] = useState("");
  const id = useRef(newId());
  const send = useMutation({
    mutationFn: () => api(path, { text, client_id: id.current }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["chat", token] });
      setText("");
      id.current = newId();
    },
  });
  const end = useRef<HTMLDivElement>(null);
  const count = found.data?.messages.length ?? 0;
  useEffect(() => {
    end.current?.scrollIntoView(); // braces: newer browsers return a promise here, which is not a cleanup
  }, [count]);

  return (
    <div className="mx-auto flex min-h-dvh max-w-lg flex-col border-line bg-surface sm:border-x">
      <header className="sticky top-0 border-b border-line bg-surface px-5 py-4">
        <h1 className="text-card font-semibold tracking-[-0.005em]">Dellivery delivery help</h1>
        <p className="label">Automated assistant. Reply STOP to stop messages.</p>
      </header>
      <Call path={path} ringing={!!found.data?.ringing} canCall={!!found.data?.can_call} />
      <ol className="flex flex-1 flex-col gap-4 px-5 py-6 text-[0.9375rem]">
        {found.isPending && <li role="status" aria-label="Loading" className="grid gap-3"><span className="skeleton h-9 w-3/4" /><span className="skeleton h-9 w-1/2" /></li>}
        {found.data?.messages.map((m, i) => (
          <li key={i} className={`max-w-[85%] ${m.sender === "customer" ? "self-end text-right" : "self-start"}`}>
            <p className={`inline-block whitespace-pre-wrap break-words rounded-card border border-line px-3.5 py-2 text-left ${m.sender === "customer" ? "bg-muted" : "bg-wash"}`}>{m.text}</p>
            <p className="label mt-1">{time(m.at)}</p>
          </li>
        ))}
        {send.isPending && <li role="status" className="label">Sending…</li>}
      </ol>
      <div ref={end} />
      <div className="sticky bottom-0 border-t border-line bg-surface p-3">
        {(found.error || send.error) && <p role="alert" className="mb-2 text-bad">{(send.error ?? found.error)!.message}</p>}
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); send.mutate(); }}>
          <input className="field h-11 text-base" aria-label="Your message" placeholder="Type your reply" value={text} maxLength={2000}
            onChange={(e) => { setText(e.target.value); id.current = newId(); }} disabled={send.isPending} />
          <button className="btn-main h-11 px-4" disabled={!text.trim() || send.isPending}>Send</button>
        </form>
      </div>
    </div>
  );
}
