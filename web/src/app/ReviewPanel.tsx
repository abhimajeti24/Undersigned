import { CheckIcon, CopyIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Problem, type Client, type Contract, type Finding, type Review, type ReviewEvent } from "./api";
import { QuoteButton } from "./Reader";
import { PillPack, Trouble, Working, messageOf, plural } from "./ui";

const needsAnswer = (f: Finding) => f.outcome !== "ok" && f.outcome !== "not_covered";
const LEVEL = { high: "Could cost you a lot", medium: "Worth raising", low: "Good to know" };

// Decisions are kept in the browser until the review is finished, so a closed tab loses nothing.
const drafts = {
  read(id: string): Record<string, boolean> {
    try {
      return JSON.parse(localStorage.getItem(`review:${id}`) ?? "{}");
    } catch {
      return {};
    }
  },
  write(id: string, decisions: Record<string, boolean> | null) {
    try {
      if (decisions) localStorage.setItem(`review:${id}`, JSON.stringify(decisions));
      else localStorage.removeItem(`review:${id}`);
    } catch {
      // Private windows can refuse storage. The review still works.
    }
  },
};

type Props = {
  client: Client;
  contract: Contract;
  picked: string | null;
  onPick: (finding: Finding, move?: boolean) => void;
  onReview: (review: Review) => void;
  onDecided: (dismissed: string[]) => void;
};

export function ReviewPanel(props: Props) {
  const { client, contract, onReview } = props;
  const review = contract.review;
  const [groups, setGroups] = useState<{ name: string; done: boolean }[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const following = useRef(false);

  const follow = useCallback(
    async (events: AsyncGenerator<ReviewEvent>) => {
      following.current = true;
      setBusy(true);
      setProblem("");
      try {
        for await (const event of events) {
          if (event.type === "groups") setGroups(event.groups.map((name) => ({ name, done: false })));
          if (event.type === "group")
            setGroups((all) => all.map((g) => (g.name === event.group ? { ...g, done: true } : g)));
          if (event.type === "review") onReview(event.review);
        }
      } catch (e) {
        // Another tab may be running this review. Look again until it moves on.
        if (e instanceof Problem && e.code === "running") {
          await new Promise((wait) => setTimeout(wait, 5000));
          const latest = await client.open(contract.id).catch(() => null);
          if (latest?.review) onReview({ ...latest.review });
        } else {
          setProblem(messageOf(e));
        }
      } finally {
        following.current = false;
        setBusy(false);
      }
    },
    [client, contract.id, onReview],
  );

  const start = async () => {
    setBusy(true);
    setProblem("");
    try {
      onReview(await client.startReview(contract.id));
    } catch (e) {
      setProblem(messageOf(e));
    } finally {
      setBusy(false);
    }
  };

  // A review that was interrupted carries on by itself when the page is opened again.
  useEffect(() => {
    if (review?.stage === "working" && review.kind && !following.current && !problem)
      void follow(client.continueReview(review.id));
  }, [review, client, follow, problem]);

  if (!review || (review.stage === "working" && !review.kind))
    return (
      <div className="intro">
        <h2>Check this contract</h2>
        <p>
          We read all of it against a checklist and show you the clauses to look at, the ones that
          are missing, and the ones that are fine. Each point links to the exact words.
        </p>
        <p>It takes a few minutes. You can close this page and come back.</p>
        {problem && <Trouble>{problem}</Trouble>}
        <button className="btn btn-main" onClick={start} disabled={busy}>
          {busy ? "Opening the contract" : "Start the check"}
        </button>
        {busy && <Working>Working out what kind of contract this is</Working>}
      </div>
    );

  if (review.stage === "failed")
    return (
      <div className="intro">
        <h2>The check did not finish</h2>
        <Trouble>{review.problem ?? "Something went wrong while reading the contract."}</Trouble>
        {problem && <Trouble>{problem}</Trouble>}
        <button className="btn btn-main" onClick={start} disabled={busy}>
          Start again
        </button>
      </div>
    );

  if (review.stage === "kind" && !busy)
    return (
      <KindQuestion
        review={review}
        problem={problem}
        onConfirm={(kind) => void follow(client.confirmKind(review.id, kind))}
      />
    );

  if (review.stage === "working" || review.stage === "kind")
    return (
      <div className="intro">
        <h2>Reading your contract</h2>
        <p>Each part is checked separately. You can close this page. The work is saved as it goes.</p>
        <ul className="progress">
          {groups.map((g) => (
            <li key={g.name} data-done={g.done}>
              <span className="pill" aria-hidden />
              {g.name}
              <span className="progress-state">{g.done ? "Checked" : "Reading"}</span>
            </li>
          ))}
        </ul>
        <p className="sr-only" role="status">
          {groups.filter((g) => g.done).length} of {groups.length} parts checked
        </p>
        {problem && (
          <Trouble retry={() => void follow(client.continueReview(review.id))}>{problem}</Trouble>
        )}
      </div>
    );

  return <Findings key={review.id} {...props} review={review} />;
}

function KindQuestion({
  review,
  problem,
  onConfirm,
}: {
  review: Review;
  problem: string;
  onConfirm: (kind: string) => void;
}) {
  const known = review.guess && review.guess in review.options ? review.guess : null;
  const [kind, setKind] = useState(known);
  return (
    <form
      className="intro"
      onSubmit={(e) => {
        e.preventDefault();
        if (kind) onConfirm(kind);
      }}
    >
      <fieldset>
        <legend>
          <h2>{known ? "Did we get this right?" : "What kind of contract is it?"}</h2>
        </legend>
        <p>
          {known
            ? `This looks like a ${review.options[known]!.toLowerCase()}. It decides which checklist we use.`
            : "We could not tell. Pick the closest checklist. If neither fits, you can still ask questions, compare versions and find dates."}
        </p>
        <div className="choices">
          {Object.entries(review.options).map(([id, name]) => (
            <label key={id} className="choice">
              <input
                type="radio"
                name="kind"
                value={id}
                checked={kind === id}
                onChange={() => setKind(id)}
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      {problem && <Trouble>{problem}</Trouble>}
      <button className="btn btn-main" disabled={!kind}>
        Check it
      </button>
    </form>
  );
}

function Findings({ client, review, picked, onPick, onReview, onDecided }: Props & { review: Review }) {
  const done = review.stage === "done";
  const [decisions, setDecisions] = useState<Record<string, boolean>>(
    () => review.decisions ?? drafts.read(review.id),
  );
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  const [copied, setCopied] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const toAnswer = review.findings.filter(needsAnswer);
  const fine = review.findings.filter((f) => !needsAnswer(f));
  const left = toAnswer.filter((f) => !(f.check_id in decisions));
  const kept = toAnswer.filter((f) => decisions[f.check_id]);
  const dropped = toAnswer.filter((f) => decisions[f.check_id] === false);

  useEffect(() => {
    onDecided(dropped.map((f) => f.check_id));
    // Only the decisions matter here. The lists are worked out from them.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [decisions, onDecided]);

  const focus = (f: Finding) =>
    requestAnimationFrame(() =>
      list.current?.querySelector<HTMLElement>(`[data-check="${f.check_id}"] h3 button`)?.focus(),
    );

  const decide = (finding: Finding, keep: boolean) => {
    const next = { ...decisions, [finding.check_id]: keep };
    setDecisions(next);
    drafts.write(review.id, next);
    move(next);
  };

  /** Go to the next one without a decision, starting from where the reader is. */
  const move = (made: Record<string, boolean>) => {
    const at = toAnswer.findIndex((f) => f.check_id === picked);
    const next = [...toAnswer.slice(at + 1), ...toAnswer.slice(0, at + 1)].find(
      (f) => !(f.check_id in made),
    );
    if (!next) return;
    onPick(next, false);
    focus(next);
  };

  const finish = async () => {
    if (left.length) return move(decisions);
    setSaving(true);
    setProblem("");
    try {
      const all = Object.fromEntries(review.findings.map((f) => [f.check_id, decisions[f.check_id] ?? true]));
      onReview(await client.decide(review.id, all));
      drafts.write(review.id, null);
      heading.current?.focus();
    } catch (e) {
      setProblem(messageOf(e));
    } finally {
      setSaving(false);
    }
  };

  const copy = async () => {
    const lines = kept.map((f) => `- ${f.title}: ${f.suggestion || f.explanation}`);
    try {
      await navigator.clipboard.writeText(`Before I sign, I would like to discuss:\n${lines.join("\n")}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 3000);
    } catch {
      setProblem("Your browser did not allow copying. Select the text instead.");
    }
  };

  const row = (f: Finding) => (
    <FindingRow
      key={f.check_id}
      finding={f}
      open={picked === f.check_id}
      decision={needsAnswer(f) ? decisions[f.check_id] : undefined}
      canDecide={!done && needsAnswer(f)}
      onOpen={() => onPick(f)}
      onShow={() => onPick(f, true)}
      onDecide={(keep) => decide(f, keep)}
    />
  );

  const missing = toAnswer.filter((f) => f.outcome === "missing").length;
  return (
    <div className="review">
      <header className="review-head">
        <h2 ref={heading} tabIndex={-1}>
          {done
            ? kept.length
              ? `${plural(kept.length, "thing")} to raise before you sign`
              : "Nothing to raise"
            : `${plural(toAnswer.length, "thing")} to look at`}
        </h2>
        <p>
          {done
            ? "This is your final list. Send it to the other side, or take it to an adviser."
            : `${missing ? `${plural(missing, "clause is", "clauses are")} missing. ` : ""}${plural(fine.length, "check looks", "checks look")} fine. Decide what matters to you.`}
        </p>
        <PillPack
          findings={review.findings}
          selected={picked}
          dismissed={(id) => decisions[id] === false}
          onPick={(f) => {
            onPick(f, false);
            focus(f);
          }}
        />
      </header>

      <ol className="findings" ref={list}>
        {(done ? kept : toAnswer).map(row)}
        {fine.length > 0 && (
          <li className="findings-group">
            <h3 className="findings-label">Looks fine</h3>
            <ol className="findings">{fine.map(row)}</ol>
          </li>
        )}
        {done && dropped.length > 0 && (
          <li className="findings-group">
            <h3 className="findings-label">Not a concern for you</h3>
            <ol className="findings">{dropped.map(row)}</ol>
          </li>
        )}
      </ol>

      {problem && <Trouble>{problem}</Trouble>}
      <footer className="panel-foot">
        {done ? (
          <>
            <button className="btn btn-main" onClick={copy} disabled={!kept.length}>
              {copied ? <CheckIcon size={18} aria-hidden /> : <CopyIcon size={18} aria-hidden />}
              {copied ? "Copied" : "Copy my list"}
            </button>
            <span className="foot-note" role="status">
              {copied ? "Paste it into an email." : "This is a reading aid, not legal advice."}
            </span>
          </>
        ) : (
          <>
            <button className="btn btn-main" onClick={finish} disabled={saving}>
              {!left.length ? "Finish" : picked || left.length < toAnswer.length ? "Next one" : "Start deciding"}
            </button>
            <span className="foot-note" role="status">
              {left.length ? `${left.length} of ${toAnswer.length} left to decide` : "All decided. You can still change your mind."}
            </span>
          </>
        )}
      </footer>
    </div>
  );
}

function FindingRow({
  finding: f,
  open,
  decision,
  canDecide,
  onOpen,
  onShow,
  onDecide,
}: {
  finding: Finding;
  open: boolean;
  decision: boolean | undefined;
  canDecide: boolean;
  onOpen: () => void;
  onShow: () => void;
  onDecide: (keep: boolean) => void;
}) {
  const body = `finding-${f.check_id}`;
  const tag =
    f.outcome === "missing"
      ? "Missing"
      : f.outcome === "unchecked"
        ? "Not checked"
        : f.outcome === "risk"
          ? LEVEL[f.severity]
          : f.outcome === "not_covered"
            ? "Not mentioned"
            : "Fine";
  return (
    <li className="finding" data-check={f.check_id} data-open={open} data-outcome={f.outcome}>
      <h3>
        <button aria-expanded={open} aria-controls={body} onClick={onOpen}>
          <span
            className="pill"
            data-outcome={decision === false ? "dismissed" : f.outcome}
            data-severity={f.severity}
            aria-hidden
          />
          <span className="finding-title">{f.title}</span>
          <span className="finding-tag">
            {decision === undefined ? tag : decision ? "Raising it" : "Not a concern"}
          </span>
        </button>
      </h3>
      <div id={body} hidden={!open}>
        <p>{f.explanation}</p>
        {f.evidence && <QuoteButton evidence={f.evidence} onShow={onShow} />}
        {f.suggestion && (
          <p className="suggestion">
            <strong>What to do.</strong> {f.suggestion}
          </p>
        )}
        {canDecide && (
          <div className="decide" role="group" aria-label={`Decide about ${f.title}`}>
            <button className="btn" aria-pressed={decision === true} onClick={() => onDecide(true)}>
              Raise it
            </button>
            <button className="btn" aria-pressed={decision === false} onClick={() => onDecide(false)}>
              Not a concern
            </button>
          </div>
        )}
      </div>
    </li>
  );
}
