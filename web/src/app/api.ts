/** Everything the app asks the server for. `sample.ts` offers the same functions without a server. */

export type Evidence = {
  start: number;
  end: number;
  page: number;
  text: string;
  /** page, x0, y0, x1, y1 as fractions of the page, from the top left */
  boxes: [number, number, number, number, number][];
};

export type Outcome = "risk" | "missing" | "ok" | "not_covered" | "unchecked";

export type Finding = {
  check_id: string;
  title: string;
  group: string;
  outcome: Outcome;
  severity: "high" | "medium" | "low";
  explanation: string;
  suggestion: string;
  evidence: Evidence | null;
};

export type Review = {
  id: string;
  stage: "working" | "kind" | "decisions" | "done" | "failed";
  guess: string | null;
  kind: string | null;
  decisions: Record<string, boolean> | null;
  problem: string | null;
  updated_at: string;
  options: Record<string, string>;
  findings: Finding[];
};

export type Anchor = {
  key: string;
  id: string;
  label: string;
  day: string | null;
  evidence: Evidence | null;
};

export type Rule = {
  key: string;
  label: string;
  anchor: string;
  direction: "before" | "on" | "after";
  amount: number;
  unit: "day" | "business_day" | "week" | "month" | "year";
  day: string | null;
  evidence: Evidence | null;
};

export type Dates = { anchors: Anchor[]; rules: Rule[]; keep: string[] | null };

export type Contract = {
  id: string;
  name: string;
  kind: string | null;
  created_at: string;
  pages: [number, number][];
  review: Review | null;
  dates: Dates | null;
};

export type Listed = {
  id: string;
  name: string;
  kind: string | null;
  created_at: string;
  pages: number;
  review: Review["stage"] | null;
  deadlines: number;
  next_deadline: string | null;
};

export type Change = {
  kind: "edited" | "added" | "removed" | "moved";
  pieces: { op: "same" | "added" | "removed"; text: string }[];
  old: Evidence | null;
  new: Evidence | null;
};

export type Explanation = { effect: "better" | "worse" | "neutral"; summary: string };
export type Comparison = { changes: Change[]; explanations: Record<string, Explanation> | null };

export type Answer = {
  status: "answered" | "not_in_document" | "unverified";
  text: string;
  quotes: (Evidence | null)[];
  read_everything: boolean;
};

export type AskEvent = { type: "step"; step: string } | ({ type: "answer" } & Answer);
export type ReviewEvent =
  | { type: "groups"; groups: string[] }
  | { type: "group"; group: string }
  | { type: "review"; review: Review };

export class Problem extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

async function send(path: string, method = "GET", body?: unknown): Promise<Response> {
  const form = body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body && !form ? { "Content-Type": "application/json" } : undefined,
      body: form ? body : JSON.stringify(body),
    });
  } catch {
    throw new Problem("offline", "We could not reach the server. Check your connection and try again.");
  }
  if (response.ok) return response;
  const detail = await response.json().catch(() => null);
  // A 422 from the framework itself has no message, and means we sent something malformed.
  throw new Problem(
    detail?.code ?? "error",
    detail?.message ?? "Something went wrong on our side. Please try again.",
  );
}

const json = async (path: string, method?: string, body?: unknown) =>
  (await send(path, method, body)).json();

/** Slow work arrives as a stream of events, so the page can show each step as it happens. */
async function* stream<T extends { type: string }>(path: string, body: unknown): AsyncGenerator<T> {
  const response = await send(path, "POST", body);
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      const parts = (waiting + value).split("\n\n");
      waiting = parts.pop()!;
      for (const part of parts) {
        const event = JSON.parse(part.replace(/^data: /, ""));
        if (event.type === "problem") throw new Problem(event.code, event.message);
        yield event;
      }
    }
  } catch (e) {
    if (e instanceof Problem) throw e;
    throw new Problem("offline", "The connection dropped. Your progress is saved. Please try again.");
  } finally {
    reader.cancel().catch(() => {});
  }
}

const of = (id: string) => `/api/contracts/${id}`;

export const live = {
  sample: false,
  prepared: [] as string[],
  open: (id: string): Promise<Contract> => json(of(id)),
  page: (id: string, number: number, width: number) => `${of(id)}/pages/${number}?width=${width}`,
  file: (id: string) => `${of(id)}/file`,
  others: async (id: string): Promise<Listed[]> =>
    (await json("/api/contracts")).filter((c: Listed) => c.id !== id),
  ask: (id: string, question: string) => stream<AskEvent>(`${of(id)}/ask`, { question }),
  startReview: (id: string): Promise<Review> => json(`${of(id)}/review`, "POST"),
  confirmKind: (review: string, kind: string) =>
    stream<ReviewEvent>(`/api/reviews/${review}/kind`, { kind }),
  continueReview: (review: string) =>
    stream<ReviewEvent>(`/api/reviews/${review}/continue`, undefined),
  decide: (review: string, decisions: Record<string, boolean>): Promise<Review> =>
    json(`/api/reviews/${review}/decisions`, "POST", { decisions }),
  compare: (old: string, newer: string): Promise<Comparison> =>
    json("/api/compare", "POST", { old, new: newer }),
  explain: (old: string, newer: string): Promise<Pick<Comparison, "explanations">> =>
    json("/api/compare/explain", "POST", { old, new: newer }),
  findDates: (id: string): Promise<Dates> => json(`${of(id)}/dates`, "POST"),
  saveDates: (
    id: string,
    days: Record<string, string | null>,
    keep: string[] | null,
  ): Promise<Dates> =>
    json(`${of(id)}/dates`, "PUT", { days, keep }),
  calendar: (id: string) => `${of(id)}/dates.ics`,
};

export type Client = typeof live;

export const account = {
  me: (): Promise<{ signed_in: boolean; sign_in_open: boolean }> => json("/api/me"),
  signOut: () => send("/auth/logout", "POST"),
  remove: () => send("/api/me", "DELETE"),
  list: (): Promise<Listed[]> => json("/api/contracts"),
  upload: (file: File): Promise<{ id: string }> => {
    const form = new FormData();
    form.append("file", file);
    return json("/api/contracts", "POST", form);
  },
  delete: (id: string) => send(of(id), "DELETE"),
};
