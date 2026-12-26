import type { Row } from "./api";

export const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Not reachable", ADDRESS_ISSUE: "Address issue", COD_NOT_READY: "Cash not ready",
  CUSTOMER_REFUSED: "Refused", FUTURE_DELIVERY_REQUESTED: "Later date asked",
};
export const LANGUAGES: Record<string, string> = { en: "English", hi: "Hindi", hinglish: "Hinglish", ta: "Tamil" };
const HANDOFFS: Record<string, string> = {
  wants_human: "asked for a person", abuse: "abusive message", unclear: "not understood", deny_order: "says not ordered",
  wants_offer: "asked for an offer", no_reply: "no reply", write_rejected: "TMS refused the change",
  write_review: "write needs review", booking_unsettled: "earlier booking unsettled", after_close: "wrote after closing", returned: "order is being returned",
  unknown_reason: "unknown NDR reason", brand_not_allowed: "not offered for this brand", outside_window_requests: "wants a date too far ahead",
  pincode_refusals: "pincode not served", taken_over: "taken over",
};
const OUTCOMES: Record<string, string> = {
  reattempt: "Rescue booked: re-attempt", address: "Rescue booked: new address", prepaid: "Rescue booked: online payment",
  rto: "Return requested", opted_out: "Opted out", closed_politely: "Closed politely", closed_by_desk: "Closed by desk",
  superseded: "Replaced by a newer case",
};
export type Tone = "red" | "amber" | "green" | "grey";
export const sentence = (code: string) => words(code).replace(/^./, (c) => c.toUpperCase()).replace(/^Ndr\b/, "NDR");
const DAY = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
/** "2026-12-28" as "Mon, 28 Dec". Anything else is shown as it is. */
export const day = (iso: string) => (/^\d{4}-\d{2}-\d{2}$/.test(iso) ? DAY.format(new Date(iso)) : iso);
export const STAGES: Record<string, string> = {
  new: "Not yet contacted", awaiting_customer: "Waiting for customer", awaiting_confirmation: "Waiting for confirmation",
  executing: "Booking", closed: "Closed",
};

export const words = (code: string | null | undefined) => (code ?? "").replaceAll("_", " ");
export const handoff = (code: string | null) => (code ? HANDOFFS[code] ?? words(code) : "");

export function status(row: Row): [string, Tone] {
  if (row.write_status === "manual_review") return ["Write needs review", "red"];
  if (row.stage === "closed") {
    const booked = ["reattempt", "address", "prepaid"].includes(row.outcome ?? "");
    return [OUTCOMES[row.outcome ?? ""] ?? "Closed", booked ? "green" : "grey"];
  }
  if (row.write_status === "unknown") return ["Checking with the TMS", "amber"];
  if (row.owner === "human") {
    if (row.operator) return [`With ${row.operator}`, "grey"];
    return [`Needs you: ${handoff(row.handoff_reason)}`, "red"];
  }
  if (row.stage === "executing") return ["Booking", "amber"];
  if (row.stage === "awaiting_confirmation") return ["Waiting for confirmation", "grey"];
  return [row.stage === "new" ? "Not yet contacted" : "Waiting for customer", "grey"];
}

export const WRITE_STATUS: Record<string, [string, Tone]> = {
  pending: ["Not yet sent", "amber"], unknown: ["No answer from the TMS yet. Checking.", "amber"],
  acknowledged: ["Accepted by the TMS", "green"], verified: ["Confirmed in the TMS", "green"],
  rejected: ["Refused by the TMS", "red"], manual_review: ["Needs a person to check", "red"],
};

const TIME = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
export const time = (iso: string | number) => TIME.format(new Date(iso));
export function since(iso: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 60) return `${minutes} min`;
  return minutes < 2880 ? `${Math.floor(minutes / 60)} h` : `${Math.floor(minutes / 1440)} days`;
}
