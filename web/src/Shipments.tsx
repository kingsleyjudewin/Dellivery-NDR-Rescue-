/** Every failed delivery, one row each. The address bar holds the view and filters. */
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api, query, type Row } from "./api";
import { LANGUAGES, REASONS, since, status, words } from "./labels";
import { go, Link, useLocation } from "./router";
import { Empty, Notice, PageHead, Shell, Status, TestData } from "./ui";

const TABS = [["all", "All"], ["needs_you", "Needs you"], ["waiting", "Waiting"], ["rescued", "Rescued"], ["closed", "Closed"]];
const EMPTY: Record<string, string> = {
  all: "No failed delivery yet.", needs_you: "Nothing needs you right now.", waiting: "No case is waiting for a customer.",
  rescued: "No rescue has been booked yet.", closed: "No case has been closed yet.",
};
const owner = (row: Row) => row.operator ?? (row.owner === "human" ? "Unclaimed" : "Agent");

const COLUMNS: { head: string; value: (row: Row) => string | number }[] = [
  { head: "AWB", value: (r) => r.awb },
  { head: "Brand", value: (r) => r.brand },
  { head: "Reason", value: (r) => REASONS[r.reason] ?? words(r.reason) },
  { head: "Language", value: (r) => LANGUAGES[r.language] ?? r.language },
  { head: "Status", value: (r) => status(r)[0] },
  { head: "Attempt", value: (r) => r.attempt_no ?? 0 },
  { head: "Handled by", value: owner },
  { head: "Last activity", value: (r) => r.last_activity },
];
type Sort = { column: number; up: boolean } | null; // null: the server's order, second attempts first

function sorted(rows: Row[], sort: Sort): Row[] {
  if (!sort) return rows;
  const value = COLUMNS[sort.column].value;
  return [...rows].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    const order = typeof x === "number" ? x - (y as number) : x.localeCompare(y as string);
    return sort.up ? order : -order;
  });
}

function Table({ rows }: { rows: Row[] }) {
  const [sort, setSort] = useState<Sort>(null);
  const toggle = (column: number) => setSort((s) => (s?.column !== column ? { column, up: true } : s.up ? { column, up: false } : null));
  return (
    <>
      <div className="hidden overflow-x-auto xl:block">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-line">
              {COLUMNS.map(({ head }, i) => (
                <th key={head} aria-sort={sort?.column === i ? (sort.up ? "ascending" : "descending") : undefined} className="px-3 first:pl-4">
                  <button className="eyebrow flex h-9 items-center gap-1 hover:text-ink" onClick={() => toggle(i)}>
                    {head}{sort?.column === i && (sort.up ? <ArrowUp size={11} /> : <ArrowDown size={11} />)}
                  </button>
                </th>
              ))}
              <th><span className="sr-only">Open</span></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {sorted(rows, sort).map((row) => (
              <tr key={row.id} onClick={() => go(`/desk/cases/${row.id}`)} className="group h-11 cursor-pointer transition-colors hover:bg-wash [&>td]:px-3">
                <td className="whitespace-nowrap pl-4!">
                  <Link to={`/desk/cases/${row.id}`} className="mono font-medium">{row.awb}</Link> {row.test_data && <TestData />}
                </td>
                <td className="max-w-32 truncate">{row.brand}</td>
                <td className="whitespace-nowrap">{REASONS[row.reason] ?? words(row.reason)}</td>
                <td>{LANGUAGES[row.language]}</td>
                <td className="whitespace-nowrap"><Status value={status(row)} /></td>
                <td className="tabular-nums">{row.attempt_no ?? "–"}</td>
                <td className="max-w-32 truncate">{owner(row)}</td>
                <td className="whitespace-nowrap tabular-nums text-stone">{since(row.last_activity)} ago</td>
                <td className="w-8"><ChevronRight size={14} className="text-line-strong group-hover:text-ink" aria-hidden /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-line xl:hidden">
        {sorted(rows, sort).map((row) => (
          <li key={row.id}>
            <Link to={`/desk/cases/${row.id}`} className="grid gap-1.5 px-4 py-3 transition-colors hover:bg-wash">
              <span className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2"><span className="mono font-medium">{row.awb}</span>{row.test_data && <TestData />}</span>
                <span className="label tabular-nums">{since(row.last_activity)} ago</span>
              </span>
              <Status value={status(row)} />
              <span className="label">{row.brand} · {REASONS[row.reason] ?? words(row.reason)} · {LANGUAGES[row.language]} · Attempt {row.attempt_no ?? "–"} · {owner(row)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Shipments() {
  const location = useLocation();
  const params = new URLSearchParams(location.split("?")[1] ?? "");
  const view = params.get("view") ?? "all";
  const filters = Object.fromEntries(["awb", "reason", "language", "brand", "from", "to"].map((k) => [k, params.get(k) ?? ""]));
  const set = (name: string, value: string) => {
    value ? params.set(name, value) : params.delete(name);
    go("/desk?" + params, true);
  };
  const found = useInfiniteQuery({
    queryKey: ["cases", view, filters],
    queryFn: ({ pageParam }) => api<{ cases: Row[]; next: string | null }>("/api/desk/cases" + query({ view: view === "all" ? "" : view, ...filters, after: pageParam })),
    initialPageParam: "",
    getNextPageParam: (page) => page.next ?? undefined,
    refetchInterval: 10000,
  });
  const rows = found.data?.pages.flatMap((page) => page.cases) ?? [];
  const filtered = Object.values(filters).some(Boolean);
  return (
    <Shell title={view === "needs_you" ? "Needs you" : "Shipments"}>
      <PageHead title={view === "needs_you" ? "Needs you" : "Shipments"}>
        {view === "needs_you" ? "Cases the agent has handed to a person." : "Failed deliveries, second attempts first."}
      </PageHead>
      <div className="card overflow-hidden">
        <div role="tablist" aria-label="View" className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line px-2 [scrollbar-width:none]">
          {TABS.map(([key, label]) => (
            <button key={key} role="tab" aria-selected={view === key} onClick={() => set("view", key)}
              className={`-mb-px h-10 whitespace-nowrap border-b-2 px-3 font-medium transition-colors ${view === key ? "border-ink text-ink" : "border-transparent text-stone hover:text-ink"}`}>
              {label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2 border-b border-line p-3 md:grid-cols-3 xl:grid-cols-[1.2fr_1fr_1fr_1fr_auto_auto]">
          <input className="field" placeholder="AWB" aria-label="AWB" value={filters.awb} onChange={(e) => set("awb", e.target.value)} />
          <select className="field" aria-label="Reason" value={filters.reason} onChange={(e) => set("reason", e.target.value)}>
            <option value="">All reasons</option>
            {Object.entries(REASONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          <select className="field" aria-label="Language" value={filters.language} onChange={(e) => set("language", e.target.value)}>
            <option value="">All languages</option>
            {Object.entries(LANGUAGES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          <input className="field" placeholder="Brand" aria-label="Brand" value={filters.brand} onChange={(e) => set("brand", e.target.value)} />
          <label className="label flex items-center gap-2">From<input className="field" type="date" value={filters.from} onChange={(e) => set("from", e.target.value)} /></label>
          <label className="label flex items-center gap-2">To<input className="field" type="date" value={filters.to} onChange={(e) => set("to", e.target.value)} /></label>
        </div>
        <Notice query={found} rows={8} />
        {found.data && rows.length === 0 && <Empty title={filtered ? "No case matches these filters." : EMPTY[view]} />}
        {rows.length > 0 && <Table rows={rows} />}
        {rows.length > 0 && (
          <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-2">
            <span className="label">{rows.length} shown{found.hasNextPage ? ". Sorting covers the rows shown." : ""}</span>
            {found.hasNextPage && <button className="btn" onClick={() => found.fetchNextPage()} disabled={found.isFetchingNextPage}>Show more</button>}
          </div>
        )}
      </div>
    </Shell>
  );
}
