import { ArrowLeftIcon, FileTextIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { BRAND } from "../brand";
import { live, type Client, type Contract, type Dates, type Evidence, type Finding, type Review } from "./api";
import { AskPanel } from "./AskPanel";
import { ComparePanel } from "./ComparePanel";
import { DatesPanel } from "./DatesPanel";
import { Reader, type Mark, type Shown } from "./Reader";
import { ReviewPanel } from "./ReviewPanel";
import { openSample } from "./sample";
import { Link, Trouble, Working, go, isPhone, messageOf, useAddress, useTitle } from "./ui";

const TABS = { check: "Check", ask: "Ask", compare: "Compare", dates: "Dates" };
type Tab = keyof typeof TABS;

export function Workspace({ id }: { id: string | null }) {
  const [ready, setReady] = useState<{ client: Client; contract: Contract } | null>(null);
  const [problem, setProblem] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    setProblem("");
    const client = id ? Promise.resolve(live) : openSample();
    client
      .then(async (c) => ({ client: c, contract: await c.open(id ?? "sample") }))
      .then(
        (r) => current && setReady(r),
        (e) => current && setProblem(messageOf(e)),
      );
    return () => {
      current = false;
    };
  }, [id, attempt]);

  useTitle(ready ? `${ready.contract.name} | ${BRAND}` : BRAND);

  if (problem)
    return (
      <main className="plain">
        <Trouble retry={() => setAttempt(attempt + 1)}>{problem}</Trouble>
        <Link className="btn" to="/app">
          Go to my contracts
        </Link>
      </main>
    );
  if (!ready)
    return (
      <main className="plain">
        <Working>Opening the contract</Working>
      </main>
    );
  return <Desk key={ready.contract.id} client={ready.client} start={ready.contract} />;
}

function Desk({ client, start }: { client: Client; start: Contract }) {
  const address = useAddress();
  const asked = address.searchParams.get("tab") ?? "check";
  const tab: Tab = asked in TABS ? (asked as Tab) : "check";
  const reading = address.searchParams.has("doc");

  const [contract, setContract] = useState(start);
  const [other, setOther] = useState<Contract | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [shown, setShown] = useState<Shown>(null);
  const [dismissed, setDismissed] = useState<string[]>([]);

  // A panel stays in place once opened, so answers and running work survive a change of tab.
  const opened = useRef(new Set<Tab>());
  opened.current.add(tab);

  const at = (next: { tab?: Tab; doc?: boolean }) => {
    const query = new URLSearchParams();
    const to = next.tab ?? tab;
    if (to !== "check") query.set("tab", to);
    if (next.doc) query.set("doc", "1");
    return address.pathname + (query.size ? `?${query}` : "");
  };

  const show = (id: string, evidence: Evidence | null, move: boolean) => {
    setShown({ contract: id, evidence });
    // On a phone the page opens over the panel, and the phone's own back button closes it.
    if (move && isPhone() && !reading) go(at({ doc: true }));
  };

  const pick = (finding: Finding, move?: boolean) => {
    if (move === undefined && picked === finding.check_id) {
      setPicked(null);
      return;
    }
    setPicked(finding.check_id);
    if (finding.evidence) show(contract.id, finding.evidence, move === true);
  };

  const onReview = useCallback((review: Review) => {
    setContract((c) => ({ ...c, kind: review.kind ?? c.kind, review }));
  }, []);
  const onDates = useCallback((dates: Dates) => setContract((c) => ({ ...c, dates })), []);

  const findings = contract.review?.findings ?? [];
  const marks: Mark[] =
    tab !== "check"
      ? []
      : findings.flatMap((f) =>
          f.evidence && f.check_id !== picked && !dismissed.includes(f.check_id)
            ? [{ key: f.check_id, evidence: f.evidence, tone: f.outcome === "risk" ? f.severity : "ok" }]
            : [],
        );
  const versions = tab === "compare" && other ? [contract, other] : [contract];
  const viewing = versions.some((v) => v.id === shown?.contract) ? shown!.contract : contract.id;

  return (
    <div className="desk" data-reading={reading}>
      <header className="bar">
        {client.sample ? (
          <a className="icon-btn" href="/" aria-label={`About ${BRAND}`}>
            <ArrowLeftIcon size={20} aria-hidden />
          </a>
        ) : (
          <Link className="icon-btn" to="/app" aria-label="My contracts">
            <ArrowLeftIcon size={20} aria-hidden />
          </Link>
        )}
        <h1>{contract.name}</h1>
        {client.sample && (
          <p className="sample-note">
            Made-up lease, checked in advance. <a href="/app">Check my own</a>
          </p>
        )}
        <button
          className="icon-btn open-doc"
          aria-label="Show the contract"
          onClick={() => go(at({ doc: true }))}
        >
          <FileTextIcon size={22} aria-hidden />
        </button>
      </header>

      <Reader
        client={client}
        versions={versions}
        viewing={viewing}
        marks={marks}
        shown={shown}
        onPick={(key) => {
          const finding = findings.find((f) => f.check_id === key);
          if (!finding) return;
          pick(finding, false);
          if (reading) history.back();
        }}
        onView={(id) => setShown({ contract: id, evidence: null })}
        onBack={() => (history.length > 1 ? history.back() : go(at({}), true))}
      />

      <main className="panel">
        <nav className="tabs" aria-label="What to do with this contract">
          {(Object.keys(TABS) as Tab[]).map((t) => (
            <button
              key={t}
              aria-current={t === tab ? "page" : undefined}
              onClick={() => go(at({ tab: t }), true)}
            >
              {TABS[t]}
            </button>
          ))}
        </nav>
        {(Object.keys(TABS) as Tab[]).map(
          (t) =>
            opened.current.has(t) && (
              <div className="panel-body" key={t} hidden={t !== tab}>
                {t === "check" && (
                  <ReviewPanel
                    client={client}
                    contract={contract}
                    picked={picked}
                    onPick={pick}
                    onReview={onReview}
                    onDecided={setDismissed}
                  />
                )}
                {t === "ask" && (
                  <AskPanel
                    client={client}
                    contract={contract}
                    onShow={(e, move) => show(contract.id, e, move)}
                  />
                )}
                {t === "compare" && (
                  <ComparePanel
                    client={client}
                    contract={contract}
                    onOther={setOther}
                    onShow={(c, e) => show(c, e, true)}
                  />
                )}
                {t === "dates" && (
                  <DatesPanel
                    client={client}
                    contract={contract}
                    onDates={onDates}
                    onShow={(e) => show(contract.id, e, true)}
                  />
                )}
              </div>
            ),
        )}
      </main>
    </div>
  );
}
