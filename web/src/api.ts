export type Row = {
  id: string; awb: string; brand: string; reason: string; language: string; stage: string; owner: string;
  operator: string | null; handoff_reason: string | null; outcome: string | null; write_status: string | null;
  attempt_no: number | null; last_activity: string; test_data: boolean;
};
export type Message = {
  sender: "customer" | "agent" | "operator"; text: string; at: string; note?: string;
  understood?: { intent: string | null; day: string | null; slot: string | null; path: string | null };
};
export type Write = { id: string; action: string; status: string; attempts: number; summary: string };
export type CaseDetail = Row & {
  previous_case_id: string | null; messages: Message[]; writes: Write[];
  events: { type: string; actor: string; detail: Record<string, unknown> | null; at: string }[];
  draft: Record<string, string>; opted_out: boolean; chat_path: string;
  voice?: { why_not: string | null; ringing: boolean }; // absent when voice calls are off
  limit?: string; // why this login may not change a booking or check the TMS; absent for the desk
  shipment: {
    status?: string; next_attempt?: { date?: string; slot?: string } | null; customer?: string; phone?: string;
    city?: string; item?: string; cod_amount?: number | null; stale?: boolean; error?: string;
  };
};
export type Group = { key: string; contacted: number; rescues_booked: number; rate: number | null };
export type Metrics = {
  ndrs: number; contacted: number; replied: number; rescues_booked: number; rescue_rate: number | null;
  returns: number; opted_out: number; needs_you: number; desk_queue: number; unknown_writes: number;
  median_minutes_to_resolve: number | null; cost_per_rescue_inr: number | null; cost_basis: string;
  by_reason: Group[]; by_language: Group[]; by_resolver: Group[];
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, body?: unknown, method = body === undefined ? "GET" : "POST"): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "No connection to the server.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.error?.message ?? "The server could not answer.");
  return data as T;
}

export function query(params: Record<string, string | undefined>): string {
  const set = Object.entries(params).filter(([, value]) => value) as [string, string][];
  return set.length ? "?" + new URLSearchParams(set).toString() : "";
}
