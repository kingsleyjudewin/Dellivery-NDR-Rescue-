import type { ReactNode } from "react";
import { time, type Tone } from "./labels";
import { Link } from "./router";

const TONES: Record<Tone, string> = {
  red: "border-red-200 bg-red-50 text-red-800", amber: "border-amber-200 bg-amber-50 text-amber-900",
  green: "border-green-200 bg-green-50 text-green-800", grey: "border-neutral-200 bg-neutral-50 text-neutral-700",
};

/** Colour never stands alone: the words say the same thing. */
export function Status({ value: [text, tone] }: { value: [string, Tone] }) {
  return <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-medium ${TONES[tone]}`}>{text}</span>;
}

/** Set by the demo seed script, so test cases are never read as real ones. */
export const TestData = () => <span className="rounded border border-neutral-400 px-1 text-xs font-medium text-neutral-600">Test data</span>;

export function Page({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="border-b border-neutral-200 bg-white">
        <nav className="mx-auto flex max-w-7xl items-center gap-4 px-3 py-2">
          <span className="font-semibold">Dellivery Rescue</span>
          <Link to="/desk" className="link">Inbox</Link>
          <Link to="/desk/results" className="link">Results</Link>
        </nav>
      </header>
      <main className="mx-auto max-w-7xl p-3">{children}</main>
    </>
  );
}

/** Loading and failure. Old data stays on screen, with its time, when a refresh fails. */
export function Notice({ query }: { query: { isPending: boolean; error: Error | null; dataUpdatedAt: number; refetch: () => unknown } }) {
  if (query.error) {
    return (
      <div role="alert" className="mb-2 flex flex-wrap items-center gap-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-red-800">
        <span>{query.error.message}{query.dataUpdatedAt ? ` Showing data from ${time(query.dataUpdatedAt)}.` : ""}</span>
        <button className="btn" onClick={() => query.refetch()}>Retry</button>
      </div>
    );
  }
  return query.isPending ? <p role="status" className="p-3 text-neutral-600">Loading…</p> : null;
}
