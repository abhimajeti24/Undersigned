import { CalendarPlusIcon } from "@phosphor-icons/react";
import { useState } from "react";
import type { Client, Contract, Dates, Evidence, Rule } from "./api";
import { QuoteButton } from "./Reader";
import { Trouble, Working, longDate, messageOf, plural } from "./ui";

const UNIT = { day: "day", business_day: "working day", week: "week", month: "month", year: "year" };

const howCounted = (rule: Rule, anchor: string) =>
  rule.direction === "on" || rule.amount === 0
    ? `When ${anchor}`
    : `${plural(rule.amount, UNIT[rule.unit])} ${rule.direction} ${anchor}`;

export function DatesPanel({
  client,
  contract,
  onDates,
  onShow,
}: {
  client: Client;
  contract: Contract;
  onDates: (dates: Dates) => void;
  onShow: (evidence: Evidence) => void;
}) {
  const dates = contract.dates;
  const [chosen, setChosen] = useState<string[] | null>(dates?.keep ?? null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const work = async (job: () => Promise<Dates>) => {
    setBusy(true);
    setProblem("");
    try {
      onDates(await job());
    } catch (e) {
      setProblem(messageOf(e));
    } finally {
      setBusy(false);
    }
  };

  if (!dates)
    return (
      <div className="intro">
        <h2>Dates worth remembering</h2>
        <p>
          We look for the days that matter, such as the last day to give notice, and work out the
          exact date. You check them before anything is saved.
        </p>
        {problem && <Trouble>{problem}</Trouble>}
        <button
          className="btn btn-main"
          disabled={busy}
          onClick={() => work(() => client.findDates(contract.id))}
        >
          Find the dates
        </button>
        {busy && <Working>Looking through the contract</Working>}
      </div>
    );

  const name = Object.fromEntries(dates.anchors.map((a) => [a.id, a.label]));
  const everything = [
    ...dates.anchors.map((a) => ({ ...a, how: "" })),
    ...dates.rules.map((r) => ({ ...r, how: howCounted(r, (name[r.anchor] ?? "").toLowerCase()) })),
  ];
  const known = everything
    .filter((d) => d.day)
    .sort((a, b) => a.day!.localeCompare(b.day!));
  const waiting = dates.rules.filter((r) => !r.day);
  const keep = chosen ?? everything.map((d) => d.key);
  const keeping = known.filter((d) => keep.includes(d.key)).length;
  const saved =
    client.sample ||
    (dates.keep !== null && known.every((d) => dates.keep!.includes(d.key) === keep.includes(d.key)));

  if (everything.length === 0)
    return (
      <div className="intro">
        <h2>No dates found</h2>
        <p>The contract does not set any dates or deadlines that we could find.</p>
      </div>
    );

  return (
    <div className="dates">
      <header>
        <h2>Dates worth remembering</h2>
        <p>
          {client.sample
            ? "Worked out from the lease. On your own contract you can correct any of them."
            : "Correct a date and every deadline that depends on it moves too."}
        </p>
      </header>

      <section>
        <h3>We count from these</h3>
        <ul className="anchors">
          {dates.anchors.map((a) => (
            <li key={a.id}>
              <label htmlFor={`day-${a.id}`}>{a.label}</label>
              <input
                id={`day-${a.id}`}
                type="date"
                defaultValue={a.day ?? ""}
                disabled={client.sample}
                onBlur={(e) => {
                  const day = e.target.value || null;
                  if (day !== a.day)
                    void work(() => client.saveDates(contract.id, { [a.id]: day }, dates.keep));
                }}
              />
              {!a.day && <p className="small">Fill this in to work out {plural(waiting.filter((r) => r.anchor === a.id).length, "more date")}.</p>}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h3>Put these in the calendar</h3>
        <ol className="deadlines">
          {known.map((d) => (
            <li key={d.key}>
              <label className="deadline">
                <input
                  type="checkbox"
                  checked={keep.includes(d.key)}
                  disabled={client.sample}
                  onChange={(e) =>
                    setChosen(e.target.checked ? [...keep, d.key] : keep.filter((k) => k !== d.key))
                  }
                />
                <span>
                  <time dateTime={d.day!}>{longDate(d.day!)}</time>
                  <strong>{d.label}</strong>
                  {d.how && <span className="small">{d.how}</span>}
                </span>
              </label>
              {d.evidence && <QuoteButton short evidence={d.evidence} onShow={() => onShow(d.evidence!)} />}
            </li>
          ))}
          {waiting.map((r) => (
            <li key={r.key} className="waiting">
              <span className="pill" data-outcome="missing" aria-hidden />
              <span>
                <strong>{r.label}</strong>
                <span className="small">{howCounted(r, (name[r.anchor] ?? "").toLowerCase())}</span>
              </span>
              {r.evidence && <QuoteButton short evidence={r.evidence} onShow={() => onShow(r.evidence!)} />}
            </li>
          ))}
        </ol>
      </section>

      {problem && <Trouble>{problem}</Trouble>}
      <div className="panel-foot">
        {saved && keeping > 0 ? (
          <>
            <a className="btn btn-main" href={client.calendar(contract.id)} download>
              <CalendarPlusIcon size={20} aria-hidden /> Add to my calendar
            </a>
            <span className="foot-note">Opens in Google, Apple or Outlook calendars.</span>
          </>
        ) : (
          <>
            <button
              className="btn btn-main"
              disabled={busy || saved}
              onClick={() => work(() => client.saveDates(contract.id, {}, keep))}
            >
              {keeping ? `Save ${plural(keeping, "date")}` : "Save no dates"}
            </button>
            <span className="foot-note">Check them against the contract first.</span>
          </>
        )}
      </div>
    </div>
  );
}
