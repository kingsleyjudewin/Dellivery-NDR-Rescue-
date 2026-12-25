import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api, query, type Metrics, type Row } from "./api";
import { LANGUAGES, REASONS, since, status, words } from "./labels";
import { go, Link, useLocation } from "./router";
import { Notice, Page, Status, TestData } from "./ui";

const TABS = [["needs_you", "Needs you"], ["waiting", "Waiting"], ["rescued", "Rescued"], ["closed", "Closed"]];
const EMPTY: Record<string, string> = {
  needs_you: "Nothing needs you right now.", waiting: "No case is waiting for a customer.",
  rescued: "No rescue has been booked yet.", closed: "No case has been closed yet.",
};

export function Inbox() {
  const location = useLocation();
  // The address bar holds the tab and filters, so a view can be linked and survives the back button.
  const params = new URLSearchParams(location.split("?")[1] ?? "");
  const view = params.get("view") ?? "needs_you";
  const filters = Object.fromEntries(["awb", "reason", "language", "brand", "from", "to"].map((k) => [k, params.get(k) ?? ""]));
  const set = (name: string, value: string) => {
    value ? params.set(name, value) : params.delete(name);
    go("/desk" + (params.size ? "?" + params : ""), true);
  };

  const summary = useQuery({ queryKey: ["metrics"], queryFn: () => api<Metrics>("/api/desk/metrics"), refetchInterval: 10000 });
  const cases = useInfiniteQuery({
    queryKey: ["cases", view, filters],
    queryFn: ({ pageParam }) => api<{ cases: Row[]; next: string | null }>("/api/desk/cases" + query({ view, ...filters, after: pageParam })),
    initialPageParam: "",
    getNextPageParam: (page) => page.next ?? undefined,
    refetchInterval: 10000,
  });
  const rows = cases.data?.pages.flatMap((page) => page.cases) ?? [];
  const m = summary.data;
  const filtered = Object.values(filters).some(Boolean);
  const strip: [string, string, string][] = [
    ["Needs you", m ? String(m.needs_you) : "–", "/desk?view=needs_you"],
    ["Contacted", m ? String(m.contacted) : "–", "/desk?view=waiting"],
    ["Rescues booked", m ? String(m.rescues_booked) : "–", "/desk?view=rescued"],
    ["Cost per rescue (estimate)", m?.cost_per_rescue_inr != null ? `₹${m.cost_per_rescue_inr}` : "–", "/desk/results"],
  ];

  return (
    <Page>
      <Notice query={summary} />
      <dl className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4">
        {strip.map(([label, value, to]) => (
          <Link key={label} to={to} className="panel block px-3 py-2 hover:border-blue-700">
            <dt className="text-neutral-600">{label}</dt>
            <dd className="text-xl font-semibold tabular-nums">{value}</dd>
          </Link>
        ))}
      </dl>

      <div role="tablist" className="mb-2 flex gap-1 border-b border-neutral-300">
        {TABS.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={view === key} onClick={() => set("view", key)}
            className={`-mb-px border-b-2 px-3 py-1.5 font-medium ${view === key ? "border-blue-700 text-blue-700" : "border-transparent text-neutral-600"}`}>
            {label}
          </button>
        ))}
      </div>

      <div className="mb-2 grid grid-cols-2 gap-2 md:grid-cols-6">
        <input className="field" placeholder="Search AWB" aria-label="Search AWB" value={filters.awb} onChange={(e) => set("awb", e.target.value)} />
        <select className="field" aria-label="Reason" value={filters.reason} onChange={(e) => set("reason", e.target.value)}>
          <option value="">All reasons</option>
          {Object.entries(REASONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <select className="field" aria-label="Language" value={filters.language} onChange={(e) => set("language", e.target.value)}>
          <option value="">All languages</option>
          {Object.entries(LANGUAGES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <input className="field" placeholder="Brand" aria-label="Brand" value={filters.brand} onChange={(e) => set("brand", e.target.value)} />
        <label className="flex items-center gap-1">From<input className="field" type="date" value={filters.from} onChange={(e) => set("from", e.target.value)} /></label>
        <label className="flex items-center gap-1">To<input className="field" type="date" value={filters.to} onChange={(e) => set("to", e.target.value)} /></label>
      </div>

      <Notice query={cases} />
      {cases.data && rows.length === 0 && (
        <p className="panel p-6 text-center text-neutral-600">{filtered ? "No case matches these filters." : EMPTY[view]}</p>
      )}
      {rows.length > 0 && (
        <table className="panel w-full text-left max-md:block">
          <thead className="max-md:hidden">
            <tr className="border-b border-neutral-200 text-neutral-600">
              {["AWB", "Brand", "Reason", "Language", "Status", "Attempt", "Waiting since", "Owner"].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}
            </tr>
          </thead>
          <tbody className="max-md:block">
            {rows.map((row) => (
              <tr key={row.id} onClick={() => go(`/desk/cases/${row.id}`)}
                className="cursor-pointer border-b border-neutral-100 last:border-0 hover:bg-blue-50 max-md:flex max-md:flex-wrap max-md:items-center max-md:gap-x-3 max-md:gap-y-1 max-md:p-3 md:[&>td]:px-3 md:[&>td]:py-2">
                <td><Link to={`/desk/cases/${row.id}`} className="link font-medium">{row.awb}</Link> {row.test_data && <TestData />}</td>
                <td>{row.brand}</td>
                <td>{REASONS[row.reason] ?? words(row.reason)}</td>
                <td>{LANGUAGES[row.language]}</td>
                <td className="max-md:basis-full"><Status value={status(row)} /></td>
                <td className="tabular-nums"><span className="md:hidden">Attempt </span>{row.attempt_no ?? "–"}</td>
                <td className="tabular-nums">{since(row.last_activity)}</td>
                <td>{row.operator ?? (row.owner === "human" ? "Unclaimed" : "Agent")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {cases.hasNextPage && <button className="btn mt-2" onClick={() => cases.fetchNextPage()} disabled={cases.isFetchingNextPage}>Show more</button>}
    </Page>
  );
}
