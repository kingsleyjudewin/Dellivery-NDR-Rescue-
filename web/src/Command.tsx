/** The command center. Every number comes from /api/desk/metrics or /api/desk/cases. */
import { useQueries, useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { api, query, type Metrics, type Row } from "./api";
import { Bars, Columns, Legend, rate } from "./charts";
import { LANGUAGES, REASONS, since, status, time, words } from "./labels";
import { Link } from "./router";
import { Card, Empty, Notice, PageHead, Shell, Status, TestData } from "./ui";

const cases = (view: string) => ({
  queryKey: ["cases", view, "command"], refetchInterval: 10000,
  queryFn: () => api<{ cases: Row[]; next: string | null }>("/api/desk/cases" + query({ view })),
});

/** The last seven days in India, oldest first, as the dates the metrics filter takes. */
function week(): { day: string; label: string }[] {
  return Array.from({ length: 7 }, (_, i) => {
    const at = new Date(Date.now() - (6 - i) * 86_400_000);
    return {
      day: at.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }),
      label: at.toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }),
    };
  });
}

function Figure({ label, value, note, to }: { label: string; value: string; note?: string; to: string }) {
  return (
    <Link to={to} className="group block bg-surface px-4 py-4 transition-colors duration-150 hover:bg-wash">
      <span className="label">{label}</span>
      <span className="mt-1.5 block whitespace-nowrap text-[1.25rem] font-semibold leading-7 tracking-[-0.025em] tabular-nums sm:text-[1.625rem] xl:text-[1.375rem] 2xl:text-[1.75rem]">{value}</span>
      <span className="label mt-2 block min-h-4">{note}</span>
    </Link>
  );
}

function Figures({ m }: { m: Metrics }) {
  const closed = m.by_resolver.reduce((sum, g) => sum + g.contacted, 0);
  const saving = `₹${(m.rescues_booked * 150).toLocaleString("en-IN")}–${(m.rescues_booked * 200).toLocaleString("en-IN")}`;
  return (
    <div className="card grid grid-cols-2 gap-px overflow-hidden bg-line md:grid-cols-3 xl:grid-cols-6">
      <Figure label="Failed deliveries" value={String(m.ndrs)} note="Orders in the queue" to="/desk?view=all" />
      <Figure label="Contacted" value={String(m.contacted)} note={`${m.replied} replied`} to="/desk?view=all" />
      <Figure label="Closed" value={String(closed)} note="Contacted and finished" to="/desk?view=closed" />
      <Figure label="Rescues booked" value={String(m.rescues_booked)} note="Booked, not delivered" to="/desk?view=rescued" />
      <Figure label="Rescue rate" value={rate({ rate: m.rescue_rate, rescues_booked: m.rescues_booked, contacted: m.contacted })}
        note={m.rescue_rate === null ? "A percentage from 30 contacted" : "Of contacted orders"} to="/desk/results" />
      <Figure label="Possible RTO saving" value={m.rescues_booked ? saving : "₹0"} note="Only if all are delivered" to="/desk/results" />
    </div>
  );
}

function CaseList({ rows, empty }: { rows: Row[]; empty: string }) {
  if (!rows.length) return <Empty title={empty} />;
  return (
    <ul className="divide-y divide-line">
      {rows.map((row) => (
        <li key={row.id}>
          <Link to={`/desk/cases/${row.id}`} className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-wash">
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2"><span className="mono font-medium">{row.awb}</span>{row.test_data && <TestData />}</span>
              <span className="label block truncate">{row.brand} · {REASONS[row.reason] ?? words(row.reason)} · {LANGUAGES[row.language]}</span>
            </span>
            <span className="min-w-0 text-right text-support">
              <Status value={status(row)} />
              <span className="label block tabular-nums">{since(row.last_activity)} ago</span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

const More = ({ view }: { view: string }) => (
  <Link to={`/desk?view=${view}`} className="inline-flex items-center gap-1 font-medium text-graphite hover:text-ink">View all <ArrowRight size={13} /></Link>
);

export function Command() {
  const summary = useQuery({ queryKey: ["metrics"], queryFn: () => api<Metrics>("/api/desk/metrics"), refetchInterval: 10000 });
  const days = week();
  const daily = useQueries({ queries: days.map(({ day }) => ({
    queryKey: ["metrics", day], refetchInterval: 60000,
    queryFn: () => api<Metrics>("/api/desk/metrics" + query({ from: day, to: day })),
  })) });
  const [needs, waiting, rescued] = useQueries({ queries: [cases("needs_you"), cases("waiting"), cases("rescued")] });
  const m = summary.data;
  const recent = [...(needs.data?.cases ?? []), ...(waiting.data?.cases ?? []), ...(rescued.data?.cases ?? [])];
  const latest = [...new Map(recent.map((r) => [r.id, r])).values()].sort((a, b) => b.last_activity.localeCompare(a.last_activity)).slice(0, 6);
  return (
    <Shell title="Command Center">
      <PageHead title="Command Center" aside={summary.dataUpdatedAt ? `Updated ${time(summary.dataUpdatedAt)}` : null}>
        A real-time view of delivery recovery operations.
      </PageHead>
      <Notice query={summary} />
      {m && (
        <div className="grid gap-4">
          <Figures m={m} />
          <div className="grid items-start gap-4 xl:grid-cols-2">
            <Card title="Needs you" aside={<More view="needs_you" />}>
              <Notice query={needs} />
              {needs.data && <CaseList rows={needs.data.cases.slice(0, 6)} empty="Nothing needs you right now." />}
            </Card>
            <Card title="Latest activity" aside="Most recently changed cases">
              <Notice query={waiting} />
              {waiting.data && <CaseList rows={latest} empty="No activity yet." />}
            </Card>
          </div>
          <Card title="Recovery over seven days" aside={<Legend />}>
            {daily.some((d) => d.data?.contacted) ? (
              <Columns days={days.map((d, i) => ({ label: d.label, contacted: daily[i].data?.contacted ?? 0, rescues_booked: daily[i].data?.rescues_booked ?? 0 }))} />
            ) : <Empty title="No order in these seven days has been contacted yet." />}
            <p className="label border-t border-line px-4 py-2">Counted by the day the delivery failed.</p>
          </Card>
          <div className="grid gap-4 xl:grid-cols-2">
            <Card title="By failure reason" aside={<Legend />}>
              {m.by_reason.length ? <div className="py-1"><Bars groups={m.by_reason} name={(k) => REASONS[k] ?? words(k)} /></div> : <Empty title="No data yet." />}
            </Card>
            <Card title="By language" aside={<Legend />}>
              {m.by_language.length ? <div className="py-1"><Bars groups={m.by_language} name={(k) => LANGUAGES[k] ?? k} /></div> : <Empty title="No data yet." />}
            </Card>
          </div>
        </div>
      )}
    </Shell>
  );
}
