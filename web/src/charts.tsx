/** One measure in one colour: rescues booked (olive) out of orders contacted (the pale track). */
import type { ReactNode } from "react";
import type { Group } from "./api";

const share = (part: number, whole: number) => (whole ? `${(100 * part) / whole}%` : "0%");

export function Legend() {
  return (
    <span className="flex gap-3 whitespace-nowrap">
      <span className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-olive" />Rescues booked</span>
      <span className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-muted" />Contacted</span>
    </span>
  );
}

/** A rate is shown from 30 contacted orders; below that, the counts (the server decides: rate is null). */
export function rate(g: Pick<Group, "rate" | "rescues_booked" | "contacted">): string {
  return g.rate === null ? `${g.rescues_booked} of ${g.contacted}` : `${Math.round(g.rate * 100)}%`;
}

export function Bars({ groups, name }: { groups: Group[]; name: (key: string) => string }): ReactNode {
  const largest = Math.max(1, ...groups.map((g) => g.contacted));
  return (
    <table className="w-full">
      <thead className="sr-only"><tr><th>Group</th><th>Share of contacted</th><th>Contacted</th><th>Rescues booked</th><th>Rescue rate</th></tr></thead>
      <tbody>
        {groups.map((g) => (
          <tr key={g.key} className="group transition-colors hover:bg-wash" title={`${name(g.key)}: ${g.rescues_booked} booked of ${g.contacted} contacted`}>
            <th scope="row" className="w-36 py-2 pl-4 text-left font-medium text-graphite">{name(g.key)}</th>
            <td className="py-2">
              <div className="h-2.5 rounded-r bg-muted" style={{ width: share(g.contacted, largest) }}>
                <div className="h-full rounded-r bg-olive" style={{ width: share(g.rescues_booked, g.contacted) }} />
              </div>
            </td>
            <td className="sr-only">{g.contacted}</td>
            <td className="sr-only">{g.rescues_booked}</td>
            <td className="w-24 py-2 pr-4 text-right tabular-nums">{rate(g)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export type Day = { label: string; contacted: number; rescues_booked: number };

export function Columns({ days }: { days: Day[] }) {
  const largest = Math.max(1, ...days.map((d) => d.contacted));
  return (
    <ol className="flex h-44 items-end gap-2 px-4 pb-3 pt-5 sm:gap-4">
      {days.map((d) => (
        <li key={d.label} tabIndex={0} className="group relative flex h-full flex-1 flex-col justify-end text-center">
          <span className="pointer-events-none absolute -top-4 left-1/2 z-10 -translate-x-1/2 whitespace-nowrap rounded-control bg-ink px-2 py-0.5 text-meta text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus:opacity-100">
            {d.rescues_booked} booked of {d.contacted}
          </span>
          <div className="relative mx-auto w-full max-w-10 flex-1">
            <div className="absolute inset-x-0 bottom-0 rounded-t bg-muted" style={{ height: share(d.contacted, largest) }}>
              <div className="absolute inset-x-0 bottom-0 rounded-t bg-olive" style={{ height: share(d.rescues_booked, d.contacted) }} />
            </div>
          </div>
          <span className="label mt-2 whitespace-nowrap border-t border-line pt-1.5">
            {d.label.split(" ")[0]}<span className="max-sm:hidden"> {d.label.split(" ")[1]}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
