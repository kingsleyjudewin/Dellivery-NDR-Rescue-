import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CaseDetail } from "./api";
import { handoff, LANGUAGES, REASONS, status, time, words, WRITE_STATUS } from "./labels";
import { Link } from "./router";
import { Notice, Page, Status, TestData } from "./ui";

/** Every change goes to the API, which decides. The page then reads the case again. */
function useChange(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ verb, body }: { verb: string; body?: unknown }) => api(`/api/desk/cases/${id}/${verb}`, body, "POST"),
    onSettled: () => client.invalidateQueries({ queryKey: ["case", id] }),
  });
}
type Change = ReturnType<typeof useChange>;

export function Case({ id, operator }: { id: string; operator: string }) {
  const found = useQuery({ queryKey: ["case", id], queryFn: () => api<CaseDetail>(`/api/desk/cases/${id}`), refetchInterval: 3000 });
  const change = useChange(id);
  const c = found.data;
  if (!c) return <Page><Notice query={found} /></Page>;
  const mine = c.operator === operator;
  return (
    <Page>
      <Notice query={found} />
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link to="/desk" className="link">← Inbox</Link>
        <h1 className="text-base font-semibold">{c.awb}</h1>
        {c.test_data && <TestData />}
        <span>{c.brand} · {REASONS[c.reason] ?? words(c.reason)} · {LANGUAGES[c.language]}</span>
        <Status value={status(c)} />
        {c.previous_case_id && <Link to={`/desk/cases/${c.previous_case_id}`} className="link">Earlier case</Link>}
      </div>
      <div className="grid gap-3 pb-44 md:grid-cols-[1fr_22rem]">
        <Conversation c={c} />
        <aside className="grid content-start gap-3 md:row-span-2">
          <Shipment c={c} />
          <Collected c={c} />
          <Writes c={c} />
          {mine && c.stage !== "closed" && !c.opted_out && <Actions change={change} />}
        </aside>
        <Timeline c={c} />
      </div>
      <TakeoverBar c={c} mine={mine} change={change} />
    </Page>
  );
}

function Conversation({ c }: { c: CaseDetail }) {
  return (
    <section className="panel">
      <h2 className="heading">Conversation</h2>
      {c.messages.length === 0 && <p className="p-3 text-neutral-600">No message yet.</p>}
      <ol className="grid gap-3 p-3">
        {c.messages.map((m, i) => (
          <li key={i} className={`max-w-[85%] ${m.sender === "customer" ? "justify-self-start" : "justify-self-end text-right"}`}>
            <p className={`inline-block rounded border px-3 py-2 text-left whitespace-pre-wrap break-words ${m.sender === "customer" ? "border-neutral-200 bg-neutral-100" : "border-blue-200 bg-blue-50"}`}>{m.text}</p>
            <p className="text-xs text-neutral-500">
              {m.sender === "customer" ? "Customer" : m.sender === "agent" ? "Agent" : "Desk"} · {time(m.at)}
              {m.understood?.intent && ` · ${m.understood.intent === "unclear" ? "Not understood" : `Understood: ${[words(m.understood.intent), m.understood.day, m.understood.slot].filter((v) => v && v !== "none").join(", ")}`}`}
              {m.note && ` · ${m.note}`}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Facts({ items }: { items: [string, string | number | null | undefined][] }) {
  return (
    <dl className="grid grid-cols-[7rem_1fr] gap-x-2 gap-y-1 p-3">
      {items.filter(([, value]) => value !== null && value !== undefined && value !== "").map(([label, value]) => (
        <div key={label} className="contents"><dt className="text-neutral-500">{label}</dt><dd className="break-words">{value}</dd></div>
      ))}
    </dl>
  );
}

function Shipment({ c }: { c: CaseDetail }) {
  const s = c.shipment;
  return (
    <section className="panel">
      <h2 className="heading">Shipment</h2>
      {(s.error || s.stale) && <p className="px-3 pt-2 text-amber-800">{s.error ?? "The TMS did not answer. This may be out of date."}</p>}
      <Facts items={[
        ["TMS status", words(s.status).toLowerCase()], ["Next attempt", s.next_attempt ? `${s.next_attempt.date ?? ""} ${s.next_attempt.slot ?? ""}` : null],
        ["Attempt", c.attempt_no], ["Customer", s.customer], ["Phone", s.phone], ["City", s.city], ["Item", s.item],
        ["To collect", s.cod_amount ? `₹${s.cod_amount}` : "Nothing"],
      ]} />
      <p className="border-t border-neutral-100 px-3 py-2"><a className="link" href={c.chat_path} target="_blank" rel="noreferrer">Open the customer chat page</a></p>
    </section>
  );
}

function Collected({ c }: { c: CaseDetail }) {
  const items = Object.entries(c.draft).map(([key, value]): [string, string] => [words(key), words(value)]);
  return (
    <section className="panel">
      <h2 className="heading">Collected details</h2>
      {items.length ? <Facts items={items} /> : <p className="p-3 text-neutral-600">Nothing collected yet.</p>}
      {c.handoff_reason && <p className="px-3 pb-3">Sent to desk: {handoff(c.handoff_reason)}.</p>}
    </section>
  );
}

function Writes({ c }: { c: CaseDetail }) {
  return (
    <section className="panel">
      <h2 className="heading">Changes sent to the TMS</h2>
      {c.writes.length === 0 && <p className="p-3 text-neutral-600">Nothing has been sent.</p>}
      <ul className="divide-y divide-neutral-100">
        {c.writes.map((w) => (
          <li key={w.id} className="grid gap-1 p-3">
            <span>{w.summary}</span>
            <span><Status value={WRITE_STATUS[w.status] ?? [w.status, "grey"]} /> <span className="text-xs text-neutral-500">{w.attempts} {w.attempts === 1 ? "try" : "tries"}</span></span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const ACTIONS: Record<string, string> = {
  reattempt: "Book a re-attempt", address: "Change the address", prepaid: "Switch to online payment",
  rto: "Return to sender", opt_out: "Stop all messages",
};
const ADDRESS: [string, string][] = [["line1", "House and street"], ["landmark", "Landmark"], ["city", "City"], ["pincode", "Pincode"]];

function Actions({ change }: { change: Change }) {
  const [action, setAction] = useState("reattempt");
  const [values, setValues] = useState<Record<string, string>>({ slot: "morning" });
  const [sure, setSure] = useState(false);
  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }));
  const fields = action === "reattempt" ? ["date", "slot"] : action === "address" ? ADDRESS.map(([name]) => name) : [];
  const final = action === "rto" || action === "opt_out";
  return (
    <form className="panel" onSubmit={(event) => {
      event.preventDefault();
      if (final && !sure) return setSure(true);
      setSure(false);
      change.mutate({ verb: "actions", body: { action, ...Object.fromEntries(fields.map((f) => [f, values[f]])) } });
    }}>
      <h2 className="heading">Act for the customer</h2>
      <div className="grid gap-2 p-3">
        <select className="field" aria-label="Action" value={action} onChange={(e) => { setAction(e.target.value); setSure(false); }}>
          {Object.entries(ACTIONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        {action === "reattempt" && (
          <>
            <input className="field" type="date" aria-label="Date" required value={values.date ?? ""} onChange={(e) => set("date", e.target.value)} />
            <select className="field" aria-label="Slot" value={values.slot} onChange={(e) => set("slot", e.target.value)}>
              {["morning", "afternoon", "evening"].map((slot) => <option key={slot}>{slot}</option>)}
            </select>
          </>
        )}
        {action === "address" && ADDRESS.map(([name, label]) => (
          <input key={name} className="field" placeholder={label} aria-label={label} required value={values[name] ?? ""} onChange={(e) => set(name, e.target.value)} />
        ))}
        {sure && <p className="text-red-700">This cannot be undone from here. Press again to confirm.</p>}
        <button className="btn-main" disabled={change.isPending}>{change.isPending ? "Sending…" : sure ? `Confirm: ${ACTIONS[action]}` : ACTIONS[action]}</button>
      </div>
    </form>
  );
}

function Timeline({ c }: { c: CaseDetail }) {
  return (
    <section className="panel">
      <h2 className="heading">Timeline</h2>
      <ol className="grid gap-1 p-3">
        {c.events.map((e, i) => (
          <li key={i} className="flex flex-wrap gap-x-2">
            <span className="w-28 shrink-0 text-neutral-500 tabular-nums">{time(e.at)}</span>
            <span>{words(e.type)}</span>
            <span className="text-neutral-500">{e.actor.replace("operator:", "")}{e.detail?.reason ? ` · ${words(String(e.detail.reason))}` : ""}{e.detail?.note ? ` · ${e.detail.note}` : ""}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Fixed at the bottom, so takeover is always in reach. */
function TakeoverBar({ c, mine, change }: { c: CaseDetail; mine: boolean; change: Change }) {
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [closing, setClosing] = useState(false);
  const closed = c.stage === "closed";
  const takenByOther = !!c.operator && !mine;
  return (
    <div className="fixed inset-x-0 bottom-0 border-t border-neutral-300 bg-white">
      <div className="mx-auto grid max-w-7xl gap-2 p-3">
        {change.error && <p role="alert" className="text-red-700">{change.error.message}</p>}
        {c.opted_out && <p className="font-medium">Customer opted out. Messages are blocked.</p>}
        {takenByOther && <p className="font-medium">{c.operator} is handling this case.</p>}
        {closed && !c.opted_out && !mine && <p className="text-neutral-600">This case is closed.</p>}
        {!closed && !mine && !takenByOther && (
          <button className="btn-main justify-self-start" disabled={change.isPending} onClick={() => change.mutate({ verb: "takeover" })}>Take over</button>
        )}
        {!c.opted_out && (mine || takenByOther) && (
          <form className="flex gap-2" onSubmit={(event) => {
            event.preventDefault();
            change.mutate({ verb: "messages", body: { text } }, { onSuccess: () => setText("") });
          }}>
            <input className="field" aria-label="Reply to the customer" placeholder="Reply to the customer" value={text} maxLength={2000}
              disabled={!mine} onChange={(e) => setText(e.target.value)} />
            <button className="btn-main" disabled={!mine || !text.trim() || change.isPending}>Send</button>
          </form>
        )}
        {mine && !closed && !closing && (
          <div className="flex gap-2">
            <button className="btn" disabled={change.isPending || c.opted_out} onClick={() => change.mutate({ verb: "handback" })}>Hand back to the agent</button>
            <button className="btn" onClick={() => setClosing(true)}>Close case</button>
          </div>
        )}
        {mine && !closed && closing && (
          <form className="flex flex-wrap gap-2" onSubmit={(event) => {
            event.preventDefault();
            change.mutate({ verb: "close", body: { note } }, { onSuccess: () => setClosing(false) });
          }}>
            <input className="field flex-1" aria-label="Closing note" placeholder="What was done?" required maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn-main" disabled={change.isPending}>Close case</button>
            <button type="button" className="btn" onClick={() => setClosing(false)}>Cancel</button>
          </form>
        )}
      </div>
    </div>
  );
}
