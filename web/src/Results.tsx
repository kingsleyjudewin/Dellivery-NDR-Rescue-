import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, query, type Group, type Metrics } from "./api";
import { LANGUAGES, REASONS, words } from "./labels";
import { Notice, Page } from "./ui";

const RATE_NOTE = "A rate is shown from 30 contacted orders; below that, the counts.";

function rate(g: Group): string {
  return g.rate === null ? `${g.rescues_booked} of ${g.contacted}` : `${Math.round(g.rate * 100)}%`;
}

function Table({ title, groups, name }: { title: string; groups: Group[]; name: (key: string) => string }) {
  return (
    <section className="panel">
      <h2 className="heading">{title}</h2>
      {groups.length === 0 ? <p className="p-3 text-neutral-600">No data yet.</p> : (
        <table className="w-full text-left">
          <thead>
            <tr className="text-neutral-600 [&>th]:px-3 [&>th]:py-2 [&>th]:font-medium">
              <th></th><th className="text-right">Contacted</th><th className="text-right">Rescues booked</th><th className="text-right">Rescue rate</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.key} className="border-t border-neutral-100 tabular-nums [&>td]:px-3 [&>td]:py-2">
                <td>{name(g.key)}</td><td className="text-right">{g.contacted}</td><td className="text-right">{g.rescues_booked}</td><td className="text-right">{rate(g)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export function Results() {
  const [filters, setFilters] = useState({ from: "", to: "", brand: "" });
  const found = useQuery({ queryKey: ["metrics", filters], queryFn: () => api<Metrics>("/api/desk/metrics" + query(filters)), refetchInterval: 10000 });
  const m = found.data;
  const set = (name: string, value: string) => setFilters((f) => ({ ...f, [name]: value }));
  const facts: [string, string][] = m ? [
    ["Failed deliveries", String(m.ndrs)], ["Contacted", String(m.contacted)], ["Replied", `${m.replied} of ${m.contacted}`],
    ["Rescues booked", String(m.rescues_booked)], ["Return requested", String(m.returns)], ["Opted out", String(m.opted_out)],
    ["Waiting for the desk", String(m.desk_queue)], ["Writes unanswered", String(m.unknown_writes)],
    ["Median time to resolve", m.median_minutes_to_resolve === null ? "No closed case yet" : `${m.median_minutes_to_resolve} min`],
    ["Cost per rescue (estimate)", m.cost_per_rescue_inr === null ? "No rescue yet" : `₹${m.cost_per_rescue_inr}`],
  ] : [];
  return (
    <Page>
      <div className="mb-2 grid grid-cols-2 gap-2 md:w-2/3 md:grid-cols-3">
        <label className="flex items-center gap-1">From<input className="field" type="date" value={filters.from} onChange={(e) => set("from", e.target.value)} /></label>
        <label className="flex items-center gap-1">To<input className="field" type="date" value={filters.to} onChange={(e) => set("to", e.target.value)} /></label>
        <input className="field" placeholder="Brand" aria-label="Brand" value={filters.brand} onChange={(e) => set("brand", e.target.value)} />
      </div>
      <Notice query={found} />
      {m && (
        <div className="grid gap-3">
          <section className="panel">
            <dl className="grid grid-cols-2 gap-px bg-neutral-200 md:grid-cols-5">
              {facts.map(([label, value]) => (
                <div key={label} className="bg-white p-3"><dt className="text-neutral-600">{label}</dt><dd className="text-lg font-semibold tabular-nums">{value}</dd></div>
              ))}
            </dl>
          </section>
          <p className="text-neutral-600">
            A rescue booked is not a delivery. {m.rescues_booked > 0 && `Possible saving ₹${m.rescues_booked * 150} to ₹${m.rescues_booked * 200}, if all are delivered. `}{RATE_NOTE}
          </p>
          <Table title="By failure reason" groups={m.by_reason} name={(k) => REASONS[k] ?? words(k)} />
          <Table title="By language" groups={m.by_language} name={(k) => LANGUAGES[k] ?? k} />
          <Table title="Closed cases: agent against desk" groups={m.by_resolver} name={(k) => (k === "desk" ? "Desk" : "Agent alone")} />
          <p className="text-xs text-neutral-500">Cost basis: {m.cost_basis}</p>
        </div>
      )}
    </Page>
  );
}
