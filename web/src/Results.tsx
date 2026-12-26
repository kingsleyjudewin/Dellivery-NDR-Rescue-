import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, query, type Group, type Metrics } from "./api";
import { Bars, Legend, rate } from "./charts";
import { LANGUAGES, REASONS, words } from "./labels";
import { BrandSelect, Card, Empty, Notice, PageHead, Shell } from "./ui";

function Breakdown({ title, groups, name }: { title: string; groups: Group[]; name: (key: string) => string }) {
  return (
    <Card title={title} aside={<Legend />}>
      {groups.length ? <div className="py-1"><Bars groups={groups} name={name} /></div> : <Empty title="No data yet." />}
    </Card>
  );
}

function facts(m: Metrics): [string, string][] {
  return [
    ["Failed deliveries", String(m.ndrs)], ["Contacted", String(m.contacted)], ["Replied", `${m.replied} of ${m.contacted}`],
    ["Rescues booked", String(m.rescues_booked)],
    ["Resolved", String(m.by_resolver.reduce((sum, g) => sum + g.contacted, 0))],
    ["Rescued %", rate({ rate: m.rescue_rate, rescues_booked: m.rescues_booked, contacted: m.contacted })],
    ["Return requested", String(m.returns)], ["Opted out", String(m.opted_out)], ["Waiting for the desk", String(m.desk_queue)],
    ["Writes unanswered", String(m.unknown_writes)],
    ["Time to resolve", m.median_minutes_to_resolve === null ? "No closed case yet" : `${m.median_minutes_to_resolve} min`],
    ["Cost per rescue (estimate)", m.cost_per_rescue_inr === null ? "No rescue yet" : `₹${m.cost_per_rescue_inr}`],
    ["Possible saving", `₹${(m.rescues_booked * 150).toLocaleString("en-IN")}–${(m.rescues_booked * 200).toLocaleString("en-IN")}`],
  ];
}

export function Results() {
  const [filters, setFilters] = useState({ from: "", to: "", brand: "" });
  const found = useQuery({ queryKey: ["metrics", filters], queryFn: () => api<Metrics>("/api/desk/metrics" + query(filters)), refetchInterval: 10000 });
  const m = found.data;
  const set = (name: string, value: string) => setFilters((f) => ({ ...f, [name]: value }));
  return (
    <Shell title="Analytics">
      <PageHead title="Analytics">What was recovered, what it cost, and where it stalls.</PageHead>
      <div className="mb-4 grid grid-cols-2 gap-2 md:w-fit md:grid-cols-[auto_auto_14rem]">
        <label className="label flex items-center gap-2">From<input className="field" type="date" value={filters.from} onChange={(e) => set("from", e.target.value)} /></label>
        <label className="label flex items-center gap-2">To<input className="field" type="date" value={filters.to} onChange={(e) => set("to", e.target.value)} /></label>
        <BrandSelect className="max-md:col-span-2" value={filters.brand} onChange={(brand) => set("brand", brand)} />
      </div>
      <Notice query={found} />
      {m && (
        <div className="grid gap-4">
          <dl className="card grid grid-cols-2 gap-px overflow-hidden bg-line md:grid-cols-3 xl:grid-cols-4">
            {facts(m).map(([label, value]) => (
              <div key={label} className="bg-surface px-4 py-4">
                <dt className="label">{label}</dt>
                <dd className="mt-1.5 text-section font-semibold tracking-[-0.015em] tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="max-w-3xl text-graphite">
            A rescue booked is not a delivery. The possible saving assumes ₹150 to ₹200 a return (the client's figure) and that
            every booked rescue is delivered. A rate is shown from 30 contacted orders; below that, the counts.
          </p>
          <div className="grid gap-4 xl:grid-cols-2">
            <Breakdown title="By failure reason" groups={m.by_reason} name={(k) => REASONS[k] ?? words(k)} />
            <Breakdown title="By language" groups={m.by_language} name={(k) => LANGUAGES[k] ?? k} />
            <Breakdown title="Closed cases: agent and desk" groups={m.by_resolver} name={(k) => (k === "desk" ? "Desk" : "Agent alone")} />
          </div>
          <p className="label max-w-3xl">Cost basis: {m.cost_basis}</p>
        </div>
      )}
    </Shell>
  );
}
