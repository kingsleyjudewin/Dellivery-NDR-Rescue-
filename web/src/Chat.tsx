import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { time } from "./labels";

type Line = { sender: string; text: string; at: string };

/** A new id per message; a retry of the same message keeps it, so it is handled once. */
const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export function Chat({ token }: { token: string }) {
  const client = useQueryClient();
  const path = `/api/chat/${token}`;
  const found = useQuery({ queryKey: ["chat", token], queryFn: () => api<{ messages: Line[] }>(path), refetchInterval: 3000 });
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
    <div className="mx-auto flex min-h-dvh max-w-lg flex-col bg-white">
      <header className="border-b border-neutral-200 px-4 py-3">
        <h1 className="font-semibold">Dellivery delivery help</h1>
        <p className="text-neutral-600">Automated assistant. Reply STOP to stop messages.</p>
      </header>
      <ol className="flex flex-1 flex-col gap-3 p-4 text-base">
        {found.isPending && <li className="text-neutral-600">Loading…</li>}
        {found.data?.messages.map((m, i) => (
          <li key={i} className={`max-w-[85%] ${m.sender === "customer" ? "self-end text-right" : "self-start"}`}>
            <p className={`inline-block rounded border px-3 py-2 text-left whitespace-pre-wrap break-words ${m.sender === "customer" ? "border-blue-200 bg-blue-50" : "border-neutral-200 bg-neutral-100"}`}>{m.text}</p>
            <p className="text-xs text-neutral-500">{time(m.at)}</p>
          </li>
        ))}
        {send.isPending && <li role="status" className="text-neutral-500">Sending…</li>}
      </ol>
      <div ref={end} />
      <div className="sticky bottom-0 border-t border-neutral-200 bg-white p-3">
        {(found.error || send.error) && <p role="alert" className="mb-2 text-red-700">{(send.error ?? found.error)!.message}</p>}
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); send.mutate(); }}>
          <input className="field text-base" aria-label="Your message" placeholder="Type your reply" value={text} maxLength={2000}
            onChange={(e) => { setText(e.target.value); id.current = newId(); }} disabled={send.isPending} />
          <button className="btn-main" disabled={!text.trim() || send.isPending}>Send</button>
        </form>
      </div>
    </div>
  );
}
