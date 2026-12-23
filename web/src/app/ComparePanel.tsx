import { ArrowsDownUpIcon } from "@phosphor-icons/react";
import { Fragment, useEffect, useState } from "react";
import type { Change, Client, Comparison, Contract, Evidence, Explanation, Listed } from "./api";
import { Link, Trouble, Working, messageOf, plural } from "./ui";

const KIND = { edited: "Reworded", added: "Added", removed: "Removed", moved: "Moved" };
const EFFECT: Record<Explanation["effect"], string> = {
  better: "Better for you",
  worse: "Worse for you",
  neutral: "No real difference",
};

export function ComparePanel({
  client,
  contract,
  onOther,
  onShow,
}: {
  client: Client;
  contract: Contract;
  onOther: (other: Contract | null) => void;
  onShow: (contract: string, evidence: Evidence) => void;
}) {
  const [others, setOthers] = useState<Listed[] | null>(null);
  const [other, setOther] = useState("");
  const [swapped, setSwapped] = useState(false);
  const [result, setResult] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState<"" | "compare" | "explain">("");
  const [problem, setProblem] = useState("");
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    client.others(contract.id).then(
      (list) => {
        setOthers(list);
        if (client.sample) setOther(list[0]!.id);
      },
      (e) => setProblem(messageOf(e)),
    );
  }, [client, contract.id]);

  // The one added first is taken as the earlier version, until the reader says otherwise.
  const picked = others?.find((o) => o.id === other);
  const mineIsOld = !picked || client.sample || (contract.created_at <= picked.created_at) !== swapped;
  const [old, newer] = mineIsOld ? [contract.id, other] : [other, contract.id];

  useEffect(() => {
    if (!other) return;
    let current = true;
    setBusy("compare");
    setProblem("");
    setResult(null);
    setOpen(null);
    Promise.all([client.compare(old, newer), client.open(other)])
      .then(([comparison, opened]) => {
        if (!current) return;
        setResult(comparison);
        onOther(opened);
      })
      .catch((e) => current && setProblem(messageOf(e)))
      .finally(() => current && setBusy(""));
    return () => {
      current = false;
    };
  }, [client, old, newer, other, onOther]);

  const explain = async () => {
    setBusy("explain");
    setProblem("");
    try {
      const { explanations } = await client.explain(old, newer);
      setResult((r) => r && { ...r, explanations });
    } catch (e) {
      setProblem(messageOf(e));
    } finally {
      setBusy("");
    }
  };

  const show = (index: number, change: Change) => {
    setOpen(index);
    if (change.new) onShow(newer, change.new);
    else if (change.old) onShow(old, change.old);
  };

  const nameOf = (id: string) => (id === contract.id ? contract.name : (picked?.name ?? ""));
  const count = (effect: Explanation["effect"]) =>
    Object.values(result?.explanations ?? {}).filter((e) => e.effect === effect).length;

  return (
    <div className="compare">
      <header>
        <h2>Compare two versions</h2>
        <p>
          {client.sample
            ? "The landlord sent a second draft. This is everything that changed."
            : "They sent it back with changes? See every difference, even the ones nobody mentioned."}
        </p>
      </header>

      {others?.length === 0 && (
        <div className="intro">
          <p>There is nothing to compare with yet. Add the other version first.</p>
          <Link className="btn btn-main" to="/app">
            Add the other version
          </Link>
        </div>
      )}

      {!client.sample && others && others.length > 0 && (
        <div className="field">
          <label htmlFor="other">The other version</label>
          <select id="other" value={other} onChange={(e) => setOther(e.target.value)}>
            <option value="" disabled>
              Choose a contract
            </option>
            {others.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {picked && (
        <div className="order">
          <dl>
          <div>
            <dt>Earlier</dt>
            <dd>{nameOf(old)}</dd>
          </div>
          <div>
            <dt>Newer</dt>
            <dd>{nameOf(newer)}</dd>
          </div>
          </dl>
          {!client.sample && (
            <button className="btn btn-quiet" onClick={() => setSwapped(!swapped)}>
              <ArrowsDownUpIcon size={18} aria-hidden /> Swap
            </button>
          )}
        </div>
      )}

      {busy === "compare" && <Working>Matching the clauses</Working>}
      {problem && <Trouble>{problem}</Trouble>}

      {result && (
        <>
          <p className="tally" role="status">
            {result.changes.length === 0
              ? "No differences. The wording is the same."
              : result.explanations
                ? `${plural(result.changes.length, "change")}: ${count("better")} better for you, ${count("worse")} worse.`
                : plural(result.changes.length, "change")}
          </p>
          <ol className="changes">
            {result.changes.map((change, i) => {
              const said = result.explanations?.[i];
              return (
                <li key={i} data-open={open === i}>
                  <button className="change" onClick={() => show(i, change)}>
                    <span className="change-head">
                      <span>{KIND[change.kind]}</span>
                      {said && (
                        <span className="effect" data-effect={said.effect}>
                          {EFFECT[said.effect]}
                        </span>
                      )}
                    </span>
                    {said && <span className="change-says">{said.summary}</span>}
                    <span className="diff">
                      {change.pieces.map((p, j) => {
                        const Tag = p.op === "added" ? "ins" : p.op === "removed" ? "del" : "span";
                        return (
                          <Fragment key={j}>
                            <Tag>{p.text}</Tag>{" "}
                          </Fragment>
                        );
                      })}
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
          {result.changes.length > 0 && !result.explanations && (
            <div className="panel-foot">
              <button className="btn btn-main" onClick={explain} disabled={busy === "explain"}>
                {busy === "explain" ? "Reading the changes" : "Explain the changes"}
              </button>
              <span className="foot-note">Says who each change helps.</span>
            </div>
          )}
        </>
      )}
    </div>
  );
}
