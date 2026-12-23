/** The public sample. It runs from files, so visitors need no account and cost nothing. */

import {
  Problem,
  type Answer,
  type AskEvent,
  type Client,
  type Comparison,
  type Contract,
  type Listed,
  type Review,
} from "./api";

type Sample = {
  contract: Contract;
  other: { id: string; name: string; pages: [number, number][] };
  compare: Comparison;
  answers: ({ question: string } & Answer)[];
};

let loading: Promise<Sample> | null = null;
const load = (): Promise<Sample> =>
  (loading ??= fetch("/sample/sample.json")
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .catch(() => {
      loading = null;
      throw new Problem("offline", "The sample did not load. Check your connection and try again.");
    }));

const version = (id: string) => (id === "sample" ? "v1" : "v2");
const unavailable = () =>
  Promise.reject(new Problem("sample", "This works on your own contracts, not on the sample."));

export async function openSample(): Promise<Client> {
  const data = await load();
  const review: Review = data.contract.review!;
  return {
    sample: true,
    prepared: data.answers.map((a) => a.question),
    open: async (id) =>
      id === "sample"
        ? data.contract
        : { ...data.contract, ...data.other, review: null, dates: null },
    page: (id, number) => `/sample/${version(id)}-${number}.webp`,
    file: (id) => `/sample/lease-${version(id)}.pdf`,
    others: async () => [
      { ...data.other, pages: data.other.pages.length, kind: "lease" } as unknown as Listed,
    ],
    async *ask(_, question): AsyncGenerator<AskEvent> {
      const answer = data.answers.find((a) => a.question === question);
      if (!answer) throw new Problem("sample", "The sample can only answer the questions shown here.");
      yield { type: "answer", ...answer };
    },
    startReview: async () => review,
    confirmKind: async function* () {},
    continueReview: async function* () {},
    decide: async (_, decisions) => ({ ...review, stage: "done", decisions }),
    compare: async () => data.compare,
    explain: async () => data.compare,
    findDates: async () => data.contract.dates!,
    saveDates: unavailable,
    calendar: () => "/sample/dates.ics",
  };
}
