/** One case: the conversation, what the TMS knows, and the takeover controls. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, ChevronLeft } from "lucide-react";
import { useCallback, useContext, useState } from "react";
import { api, type CaseDetail, type Message } from "./api";
import { day, handoff, LANGUAGES, REASONS, sentence, STAGES, status, time, words, WRITE_STATUS } from "./labels";
import { Link } from "./router";
import { Card, Confirm, Empty, Notice, Operator, Shell, Status, TestData, Toast } from "./ui";

const DONE: Record<string, string> = {
  takeover: "You have taken over. The agent is silent.", voice: "The customer's chat page is ringing.", messages: "Message sent.", actions: "Change sent to the TMS.",
  handback: "Handed back to the agent.", close: "Case closed.", check: "TMS checked.", release: "Released.",
};

/** Every change goes to the API, which decides. The page then reads the case again. */
function useChange(id: string, done: (text: string) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ verb, body }: { verb: string; body?: unknown }) => api(`/api/desk/cases/${id}/${verb}`, body, "POST"),
    onSuccess: (_, { verb }) => done(DONE[verb.split("/").pop()!]),
    onSettled: () => client.invalidateQueries({ queryKey: ["case", id] }),
  });
}
type Change = ReturnType<typeof useChange>;

export function Case({ id }: { id: string }) {
  const operator = useContext(Operator);
  const found = useQuery({ queryKey: ["case", id], queryFn: () => api<CaseDetail>(`/api/desk/cases/${id}`), refetchInterval: 3000 });
  const [toast, setToast] = useState("");
  const change = useChange(id, setToast);
  const clear = useCallback(() => setToast(""), []);
  const c = found.data;
  if (!c) return <Shell title="Case"><Notice query={found} rows={8} /></Shell>;
  const mine = c.operator === operator;
  return (
    <Shell title={c.awb} crumb={
      <span className="flex items-center gap-1.5">
        <Link to="/desk?view=all" className="inline-flex items-center gap-1 text-stone hover:text-ink"><ChevronLeft size={14} />Shipments</Link>
        <span className="text-line-strong">/</span><span className="mono">{c.awb}</span>
      </span>}>
      <Notice query={found} />
      <Header c={c} />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <div className="grid gap-4">
          <Conversation c={c} footer={<Controls c={c} mine={mine} change={change} />} />
          <Timeline c={c} />
        </div>
        <aside className="grid gap-4 md:grid-cols-2 xl:grid-cols-1">
          <Recovery c={c} />
          <Shipment c={c} />
          <Writes c={c} change={change} />
          {mine && c.stage !== "closed" && !c.opted_out && (c.limit
            ? <Card title="Act for the customer"><p className="label px-4 py-3">{c.limit}</p></Card>
            : <Actions change={change} />)}
        </aside>
      </div>
      <Toast text={toast} onDone={clear} />
    </Shell>
  );
}

function Header({ c }: { c: CaseDetail }) {
  return (
    <div className="mb-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h1 className="text-page font-semibold tracking-[-0.022em]">{c.shipment.customer ?? "Customer"}</h1>
        {c.test_data && <TestData />}
        <Status value={status(c)} />
      </div>
      <p className="mt-1 flex flex-wrap gap-x-2 text-stone">
        <span className="mono self-center text-graphite">{c.awb}</span>·<span>{c.brand}</span>·
        <span>{REASONS[c.reason] ?? words(c.reason)}</span>·<span>{LANGUAGES[c.language]}</span>
        {c.previous_case_id && <Link to={`/desk/cases/${c.previous_case_id}`} className="link">Earlier case</Link>}
      </p>
    </div>
  );
}

function understood(m: Message): string | null {
  const u = m.understood;
  if (!u?.intent) return null;
  if (u.intent === "unclear") return "Not understood";
  return `Read as ${[u.intent, u.day, u.slot].filter((v) => v && v !== "none").map(words).join(" · ")}`;
}

const SENDERS = { customer: "Customer", agent: "Agent", operator: "Desk" };

function Conversation({ c, footer }: { c: CaseDetail; footer: React.ReactNode }) {
  return (
    <Card title="Conversation" aside={STAGES[c.stage] ?? words(c.stage)}>
      {c.messages.length === 0 && <Empty title="No message yet." />}
      <ol className="grid gap-4 px-4 py-5">
        {c.messages.map((m, i) => {
          const theirs = m.sender === "customer";
          return (
            <li key={i} className={`grid max-w-[82%] gap-1 ${theirs ? "justify-self-start" : "justify-items-end justify-self-end"}`}>
              <p className="label"><span className="font-medium text-graphite">{SENDERS[m.sender]}</span> · {time(m.at)}</p>
              <p className={`whitespace-pre-wrap break-words rounded-card border px-3.5 py-2 text-card ${theirs ? "border-line bg-wash" : m.sender === "operator" ? "border-ink bg-surface" : "border-line bg-surface"}`}>{m.text}</p>
              {(understood(m) || m.note) && <p className="label">{[understood(m), m.note].filter(Boolean).join(" · ")}</p>}
            </li>
          );
        })}
      </ol>
      {footer}
    </Card>
  );
}

function Facts({ items }: { items: [string, string | number | null | undefined][] }) {
  return (
    <dl className="grid grid-cols-[7.5rem_1fr] gap-x-3 gap-y-2 px-4 py-3">
      {items.filter(([, value]) => value !== null && value !== undefined && value !== "").map(([label, value]) => (
        <div key={label} className="contents"><dt className="label">{label}</dt><dd className="break-words">{value}</dd></div>
      ))}
    </dl>
  );
}

function Recovery({ c }: { c: CaseDetail }) {
  const LABELS: Record<string, string> = { action: "Wants", date: "Date", slot: "Time", line1: "House and street", landmark: "Landmark", pincode: "Pincode" };
  const collected = Object.entries(LABELS).filter(([key]) => c.draft[key]).map(([key, label]): [string, string] =>
    [label, key === "date" ? day(c.draft[key]) : key === "action" || key === "slot" ? sentence(c.draft[key]).replace("Reattempt", "Re-attempt") : c.draft[key]]);
  return (
    <Card title="Recovery">
      <Facts items={[
        ["Stage", STAGES[c.stage] ?? words(c.stage)], ["Handled by", c.operator ?? (c.owner === "human" ? "Unclaimed" : "Agent")],
        ["Sent to desk", c.handoff_reason ? sentence(handoff(c.handoff_reason)) : null], ...collected,
      ]} />
      {!collected.length && <p className="label px-4 pb-3">Nothing collected from the customer yet.</p>}
    </Card>
  );
}

function Shipment({ c }: { c: CaseDetail }) {
  const s = c.shipment;
  return (
    <Card title="Shipment" aside={c.chat_path &&
      <a className="inline-flex items-center gap-1 font-medium text-graphite hover:text-ink" href={c.chat_path} target="_blank" rel="noreferrer">Customer chat<ArrowUpRight size={13} /></a>}>
      {(s.error || s.stale) && <p className="px-4 pt-3 text-warn">{s.error ?? "The TMS did not answer. This may be out of date."}</p>}
      <Facts items={[
        ["TMS status", s.status ? (s.status === "NDR" ? "NDR" : sentence(s.status.toLowerCase()).replace("Reattempt", "Re-attempt")) : null],
        ["Next attempt", s.next_attempt ? `${day(s.next_attempt.date ?? "")} · ${s.next_attempt.slot ?? ""}` : null],
        ["Attempt", c.attempt_no], ["Phone", s.phone], ["City", s.city], ["Item", s.item],
        ["To collect", s.cod_amount ? `₹${s.cod_amount}` : "Nothing"],
      ]} />
    </Card>
  );
}

/** A change the TMS may or may not have. Release asks for a reason, and the server reads the TMS again first. */
function Review({ id, change }: { id: string; change: Change }) {
  const [reason, setReason] = useState("");
  return (
    <form className="mt-1 grid gap-2" onSubmit={(event) => {
      event.preventDefault();
      change.mutate({ verb: `writes/${id}/release`, body: { reason } });
    }}>
      <button type="button" className="btn" disabled={change.isPending}
        onClick={() => change.mutate({ verb: `writes/${id}/check` })}>Check TMS again</button>
      <input className="field" aria-label="Reason for release" placeholder="Reason for release" required maxLength={200}
        value={reason} onChange={(e) => setReason(e.target.value)} />
      <button className="btn" disabled={change.isPending || !reason.trim()}>Release, if the TMS does not have it</button>
      {change.error && <p role="alert" className="text-bad">{change.error.message}</p>}
    </form>
  );
}

function Writes({ c, change }: { c: CaseDetail; change: Change }) {
  return (
    <Card title="TMS write-back">
      {c.writes.length === 0 && <p className="label px-4 py-3">Nothing has been sent.</p>}
      <ul className="divide-y divide-line">
        {c.writes.map((w) => (
          <li key={w.id} className="grid gap-1 px-4 py-3">
            <span className="font-medium">{w.summary.replace(/\d{4}-\d{2}-\d{2}/, day)}</span>
            <span className="flex flex-wrap items-center gap-x-2">
              <Status value={WRITE_STATUS[w.status] ?? [w.status, "grey"]} />
              <span className="label">{w.attempts} {w.attempts === 1 ? "try" : "tries"}</span>
            </span>
            {w.status === "manual_review" && (c.limit
              ? <span className="label">Check TMS again and Release · {c.limit}</span>
              : <Review id={w.id} change={change} />)}
          </li>
        ))}
      </ul>
    </Card>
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
  const [asking, setAsking] = useState(false);
  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }));
  const fields = action === "reattempt" ? ["date", "slot"] : action === "address" ? ADDRESS.map(([name]) => name) : [];
  const send = () => {
    setAsking(false);
    change.mutate({ verb: "actions", body: { action, ...Object.fromEntries(fields.map((f) => [f, values[f]])) } });
  };
  return (
    <Card title="Act for the customer">
      <form className="grid gap-2 p-4" onSubmit={(event) => {
        event.preventDefault();
        action === "rto" || action === "opt_out" ? setAsking(true) : send();
      }}>
        <select className="field" aria-label="Action" value={action} onChange={(e) => setAction(e.target.value)}>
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
        <button className="btn-main" disabled={change.isPending}>{change.isPending ? "Sending…" : ACTIONS[action]}</button>
      </form>
      <Confirm open={asking} title={`${ACTIONS[action]}?`} confirm={ACTIONS[action]} onConfirm={send} onClose={() => setAsking(false)}>
        This cannot be undone from here.
      </Confirm>
    </Card>
  );
}

/** Stays at the bottom of the screen while the conversation is in view, so takeover is always in reach. */
function Controls({ c, mine, change }: { c: CaseDetail; mine: boolean; change: Change }) {
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [closing, setClosing] = useState(false);
  const closed = c.stage === "closed";
  const takenByOther = !!c.operator && !mine;
  const state = c.opted_out ? "Customer opted out. Messages are blocked."
    : closed ? "This case is closed."
    : takenByOther ? `${c.operator} is handling this case.`
    : mine ? "You have this case. The agent is silent."
    : c.owner === "human" ? "Waiting for someone on the desk." : "The agent is handling this case.";
  return (
    <div className="sticky bottom-0 z-10 grid gap-2 rounded-b-card border-t border-line bg-wash px-4 py-3">
      {change.error && <p role="alert" className="text-bad">{change.error.message}</p>}
      {c.voice && !closed && (c.voice.ringing
        ? <p className="label">Browser voice call ringing on the customer's open chat page.</p>
        : c.voice.why_not && <p className="label">{c.voice.why_not}</p>)}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Status value={[state, mine && !closed ? "green" : c.opted_out || (c.owner === "human" && !closed && !takenByOther) ? "red" : "grey"]} />
        <div className="flex flex-wrap gap-2">
          {c.voice && !c.voice.why_not && !c.voice.ringing && (
            <button className="btn" disabled={change.isPending} onClick={() => change.mutate({ verb: "voice" })}>Start browser voice call</button>
          )}
          {!closed && !mine && !takenByOther && (
            <button className="btn-main" disabled={change.isPending} onClick={() => change.mutate({ verb: "takeover" })}>Take over</button>
          )}
          {mine && !closed && (
            <>
              <button className="btn" disabled={change.isPending || c.opted_out} onClick={() => change.mutate({ verb: "handback" })}>Hand back to agent</button>
              <button className="btn" onClick={() => setClosing(true)}>Close case</button>
            </>
          )}
        </div>
      </div>
      {!c.opted_out && !closed && (mine || takenByOther) && (
        <form className="flex gap-2" onSubmit={(event) => {
          event.preventDefault();
          change.mutate({ verb: "messages", body: { text } }, { onSuccess: () => setText("") });
        }}>
          <input className="field" aria-label="Reply to the customer" placeholder="Reply to the customer" value={text} maxLength={2000} disabled={!mine} onChange={(e) => setText(e.target.value)} />
          <button className="btn-main" disabled={!mine || !text.trim() || change.isPending}>Send</button>
        </form>
      )}
      <Confirm open={closing} title="Close this case?" confirm="Close case" disabled={!note.trim()} onClose={() => setClosing(false)} onConfirm={() => {
        setClosing(false);
        change.mutate({ verb: "close", body: { note } });
      }}>
        <label className="grid gap-1.5">What was done?
          <input className="field" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <p className="label mt-1.5">A note is required.</p>
      </Confirm>
    </div>
  );
}

const ACTOR = (actor: string) => (actor.startsWith("operator:") ? "Desk" : sentence(actor));

function Timeline({ c }: { c: CaseDetail }) {
  return (
    <Card title="Timeline" aside={`${c.events.length} events`}>
      <ol className="px-4 py-4">
        {c.events.map((e, i) => {
          const detail = [e.detail?.reason && words(String(e.detail.reason)), e.detail?.note && String(e.detail.note)].filter(Boolean).join(" · ");
          const person = e.actor.startsWith("operator:") ? e.actor.slice(9) : "";
          return (
            <li key={i} className="relative grid grid-cols-[1rem_minmax(0,1fr)_auto] gap-x-2 pb-3 last:pb-0">
              {i < c.events.length - 1 && <span aria-hidden className="absolute bottom-0 left-[3px] top-3 w-px bg-line" />}
              <span aria-hidden className={`mt-[7px] size-[7px] rounded-full border ${person ? "border-ink bg-ink" : "border-stone bg-surface"}`} />
              <span>
                <span className="font-medium">{sentence(e.type)}</span>
                <span className="label block">{ACTOR(e.actor)}{person && ` · ${person}`}{detail && ` · ${detail}`}</span>
              </span>
              <span className="label tabular-nums">{time(e.at)}</span>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
