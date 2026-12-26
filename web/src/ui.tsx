/** The design system's components. Pages are built from these (docs/design-system.md). */
import { useQuery } from "@tanstack/react-query";
import { BarChart3, CircleAlert, LayoutGrid, LogOut, Menu, Package, Search, X } from "lucide-react";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, type Metrics } from "./api";
import { time, type Tone } from "./labels";
import { go, Link, useLocation } from "./router";

export const Operator = createContext("");

const DOTS: Record<Tone, string> = { red: "bg-bad", amber: "bg-warn", green: "bg-good", grey: "bg-line-strong" };

/** A small dot and the words. Colour never stands alone. */
export function Status({ value: [text, tone] }: { value: [string, Tone] }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className={`size-1.5 shrink-0 rounded-full ${DOTS[tone]}`} />
      <span className={tone === "red" ? "font-medium text-bad" : "text-graphite"}>{text}</span>
    </span>
  );
}

/** Set by the demo seed script, so test cases are never read as real ones. */
export const TestData = () => <span className="rounded border border-line-strong px-1.5 text-meta font-medium text-stone">Test data</span>;

export function Card({ title, aside, children, className = "" }: { title?: string; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title && <div className="card-head flex-wrap"><h2 className="card-title">{title}</h2>{aside && <div className="label">{aside}</div>}</div>}
      {children}
    </section>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-6 py-10 text-center">
      <p className="font-medium text-graphite">{title}</p>
      {children && <p className="label mt-1">{children}</p>}
    </div>
  );
}

type Loadable = { isPending: boolean; error: Error | null; dataUpdatedAt: number; refetch: () => unknown };

/** Loading and failure. Old data stays on screen, with its time, when a refresh fails. */
export function Notice({ query, rows = 4 }: { query: Loadable; rows?: number }) {
  if (query.error) {
    return (
      <div role="alert" className="card mb-4 flex flex-wrap items-center gap-3 px-4 py-2.5">
        <CircleAlert size={16} strokeWidth={1.75} className="text-bad" />
        <span className="flex-1">{query.error.message}{query.dataUpdatedAt ? ` Showing data from ${time(query.dataUpdatedAt)}.` : ""}</span>
        <button className="btn" onClick={() => query.refetch()}>Retry</button>
      </div>
    );
  }
  if (!query.isPending) return null;
  return (
    <div role="status" aria-label="Loading" className="card grid gap-3 p-4">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-4" style={{ width: `${92 - ((i * 17) % 40)}%` }} />)}
    </div>
  );
}

/** A consequential action asks first. The browser's own dialog element traps focus and closes on Escape. */
export function Confirm({ open, title, children, confirm, disabled, onConfirm, onClose }:
  { open: boolean; title: string; children: ReactNode; confirm: string; disabled?: boolean; onConfirm: () => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog ref={dialog} onClose={onClose}
      className="rise m-auto w-[min(26rem,calc(100vw-2rem))] rounded-dialog border border-line bg-surface p-5 text-ink shadow-overlay">
      <h2 className="text-section font-semibold tracking-[-0.01em]">{title}</h2>
      <div className="mt-2 text-graphite">{children}</div>
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" className="btn" onClick={onClose}>Cancel</button>
        <button type="button" className="btn-main" disabled={disabled} onClick={onConfirm}>{confirm}</button>
      </div>
    </dialog>
  );
}

export function Toast({ text, onDone }: { text: string; onDone: () => void }) {
  useEffect(() => {
    if (!text) return;
    const timer = setTimeout(onDone, 3500);
    return () => clearTimeout(timer);
  }, [text, onDone]);
  return (
    <div role="status" aria-live="polite" className="pointer-events-none fixed right-4 top-16 z-50">
      {text && <p className="rise card px-4 py-2.5 font-medium shadow-overlay">{text}</p>}
    </div>
  );
}

// ---- the application shell ----

const NAV = [
  { group: "Overview", items: [{ to: "/desk", label: "Command Center", icon: LayoutGrid }] },
  { group: "Operations", items: [
    { to: "/desk?view=all", label: "Shipments", icon: Package },
    { to: "/desk?view=needs_you", label: "Needs you", icon: CircleAlert },
  ] },
  { group: "Intelligence", items: [{ to: "/desk/results", label: "Analytics", icon: BarChart3 }] },
];

function active(to: string, location: string): boolean {
  if (to === "/desk") return location === "/desk";
  if (to === "/desk?view=needs_you") return location.includes("view=needs_you");
  if (to === "/desk?view=all") return (location.startsWith("/desk?") && !location.includes("view=needs_you")) || location.startsWith("/desk/cases");
  return location.startsWith(to);
}

function Nav({ needsYou, onPick }: { needsYou?: number; onPick?: () => void }) {
  const location = useLocation();
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-6 px-3 py-4" onClick={onPick}>
      <Link to="/desk" className="px-2 leading-tight">
        <span className="block text-card font-semibold tracking-[0.14em]">DELLIVERY</span>
        <span className="eyebrow">Rescue OS</span>
      </Link>
      {NAV.map(({ group, items }) => (
        <div key={group}>
          <p className="eyebrow mb-1.5 px-2">{group}</p>
          {items.map(({ to, label, icon: Icon }) => (
            <Link key={to} to={to} current={active(to, location)}
              className={`flex h-8 items-center gap-2.5 rounded-control px-2 transition-colors duration-150 ${active(to, location) ? "bg-muted font-semibold text-ink" : "font-medium text-graphite hover:bg-wash"}`}>
              <Icon size={15} strokeWidth={1.75} aria-hidden />
              <span className="flex-1">{label}</span>
              {label === "Needs you" && !!needsYou && <span className="text-meta font-semibold tabular-nums text-bad">{needsYou}</span>}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}

/** The server and its worker, from /healthz. */
function Health() {
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<{ ok: boolean }>("/healthz"), refetchInterval: 30000 });
  if (health.isPending) return null;
  return <Status value={health.data?.ok ? ["System operational", "green"] : ["System unreachable", "red"]} />;
}

function SearchBox() {
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  useEffect(() => { // "/" jumps to search from anywhere that is not already a field
    const key = (event: KeyboardEvent) => {
      if (event.key !== "/" || (event.target as HTMLElement).closest("input, textarea, select, dialog")) return;
      event.preventDefault();
      input.current?.focus();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <form role="search" className="relative w-full max-w-64" onSubmit={(event) => {
      event.preventDefault();
      go("/desk?view=all" + (text.trim() ? `&awb=${encodeURIComponent(text.trim())}` : ""));
    }}>
      <Search size={14} strokeWidth={1.75} aria-hidden className="pointer-events-none absolute left-2.5 top-2.5 text-stone" />
      <input ref={input} className="field pl-8 pr-7" aria-label="Search by AWB" placeholder="Search AWB" value={text} onChange={(e) => setText(e.target.value)} />
      <kbd className="pointer-events-none absolute right-2 top-1.5 rounded border border-line px-1.5 text-meta text-stone">/</kbd>
    </form>
  );
}

/** Ends the session on the server, then shows the sign-in page. The reload drops every cached case. */
async function signOut() {
  await api("/api/desk/logout", {});
  localStorage.removeItem("operator"); // the key main.tsx reads
  window.location.assign("/desk");
}

export function Shell({ title, crumb, children }: { title: string; crumb?: ReactNode; children: ReactNode }) {
  const operator = useContext(Operator);
  const [menu, setMenu] = useState(false);
  const summary = useQuery({ queryKey: ["metrics"], queryFn: () => api<Metrics>("/api/desk/metrics"), refetchInterval: 10000 });
  const needsYou = summary.data?.needs_you;
  useEffect(() => { document.title = `${title} · Dellivery Rescue`; }, [title]);
  return (
    <div className="min-h-dvh lg:pl-56">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-56 border-r border-line bg-surface lg:block"><Nav needsYou={needsYou} /></aside>
      {menu && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button className="absolute inset-0 bg-ink/25" aria-label="Close menu" onClick={() => setMenu(false)} />
          <aside className="rise absolute inset-y-0 left-0 w-64 bg-surface shadow-overlay">
            <button className="absolute right-3 top-4 p-1 text-stone" aria-label="Close menu" onClick={() => setMenu(false)}><X size={18} /></button>
            <Nav needsYou={needsYou} onPick={() => setMenu(false)} />
          </aside>
        </div>
      )}
      <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-porcelain/95 px-4 sm:px-6">
        <button className="-ml-1 p-1 lg:hidden" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={18} strokeWidth={1.75} /></button>
        <p className="hidden min-w-0 flex-1 truncate font-medium md:block">{crumb ?? title}</p>
        <div className="flex flex-1 justify-end md:flex-none"><SearchBox /></div>
        <span className="hidden text-support xl:block"><Health /></span>
        <span className="flex items-center gap-2" title={`Signed in as ${operator}`}>
          <span aria-hidden className="grid size-7 place-items-center rounded-full bg-ink text-meta font-semibold text-white">{operator.slice(0, 1).toUpperCase()}</span>
          <span className="hidden max-w-28 truncate text-support font-medium sm:block">{operator}</span>
        </span>
        <button className="p-1 text-stone hover:text-ink" aria-label="Sign out" title="Sign out" onClick={signOut}>
          <LogOut size={16} strokeWidth={1.75} aria-hidden />
        </button>
      </header>
      <main className="mx-auto max-w-[96rem] px-4 py-6 sm:px-6 lg:px-8">{children}</main>
    </div>
  );
}

export function BrandSelect({ value, onChange, className = "" }: { value: string; onChange: (brand: string) => void; className?: string }) {
  const found = useQuery({ queryKey: ["brands"], queryFn: () => api<{ brands: string[] }>("/api/desk/brands"), refetchInterval: 60000 });
  return (
    <select className={`field ${className}`} aria-label="Brand" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All brands</option>
      {found.data?.brands.map((brand) => <option key={brand} value={brand}>{brand}</option>)}
    </select>
  );
}

export function PageHead({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-page font-semibold tracking-[-0.022em]">{title}</h1>
        <p className="mt-0.5 text-stone">{children}</p>
      </div>
      {aside && <div className="label">{aside}</div>}
    </div>
  );
}
