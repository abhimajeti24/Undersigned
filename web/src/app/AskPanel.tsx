import { PaperPlaneRightIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import type { Answer, Client, Contract, Evidence } from "./api";
import { QuoteButton } from "./Reader";
import { Trouble, Working, messageOf } from "./ui";

type Turn = { question: string; step: string; answer?: Answer; problem?: string };

const STEPS: Record<string, string> = {
  search: "Finding the clauses that matter",
  write: "Writing an answer",
  read_all: "Reading the whole contract to be sure",
  check: "Checking every quote against the contract",
};

const IDEAS: Record<string, string[]> = {
  lease: ["Can I leave early?", "Can the rent go up?", "Who pays for repairs?", "Can I have a pet?"],
  job_offer: [
    "How much notice do I give?",
    "Can I take other work?",
    "Can they take my bonus back?",
    "Who owns what I make?",
  ],
};
const ANY = ["How do I end this contract?", "What do I have to pay?", "What happens if I'm late?"];

export function AskPanel({
  client,
  contract,
  onShow,
}: {
  client: Client;
  contract: Contract;
  onShow: (evidence: Evidence, move: boolean) => void;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const latest = useRef<HTMLLIElement>(null);
  const busy = turns.some((t) => !t.answer && !t.problem);
  const ideas = client.sample ? client.prepared : (IDEAS[contract.kind ?? ""] ?? ANY);
  const left = ideas.filter((q) => !turns.some((t) => t.question === q));

  useEffect(() => {
    latest.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);

  const ask = async (asked: string) => {
    if (busy || asked.trim().length < 3) return;
    const at = turns.length;
    const update = (part: Partial<Turn>) =>
      setTurns((all) => all.map((t, i) => (i === at ? { ...t, ...part } : t)));
    setTurns([...turns, { question: asked.trim(), step: "search" }]);
    setQuestion("");
    try {
      let answered = false;
      for await (const event of client.ask(contract.id, asked.trim())) {
        if (event.type === "step") update({ step: event.step });
        else {
          answered = true;
          update({ answer: event });
          const first = event.quotes.find((q) => q !== null);
          if (first) onShow(first, false);
        }
      }
      if (!answered) update({ problem: "The answer did not arrive. Please ask again." });
    } catch (e) {
      update({ problem: messageOf(e) });
    }
  };

  return (
    <div className="ask">
      <header>
        <h2>Ask about this contract</h2>
        <p>
          {client.sample
            ? "These answers were prepared in advance. On your own contract you can ask anything."
            : "Answers come only from the contract, with the exact words. Each question stands on its own."}
        </p>
      </header>

      <ol className="turns">
        {turns.map((t, i) => (
          <li key={i} ref={i === turns.length - 1 ? latest : null}>
            <h3>{t.question}</h3>
            {t.answer && <AnswerView answer={t.answer} onShow={(e) => onShow(e, true)} />}
            {t.problem && <Trouble>{t.problem}</Trouble>}
            {!t.answer && !t.problem && <Working>{STEPS[t.step] ?? "Working on it"}</Working>}
          </li>
        ))}
      </ol>

      {left.length > 0 && (
        <div className="ideas" role="group" aria-label="Questions to try">
          {left.map((q) => (
            <button key={q} className="chip" onClick={() => void ask(q)} disabled={busy}>
              {q}
            </button>
          ))}
        </div>
      )}

      {!client.sample && (
        <form
          className="panel-foot"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
        >
          <label htmlFor="question">Your question</label>
          <div className="ask-row">
            <input
              id="question"
              value={question}
              maxLength={500}
              autoComplete="off"
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button
              className="btn btn-main btn-round"
              aria-label="Ask"
              disabled={busy || question.trim().length < 3}
            >
              <PaperPlaneRightIcon size={20} weight="fill" aria-hidden />
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function AnswerView({ answer, onShow }: { answer: Answer; onShow: (evidence: Evidence) => void }) {
  const quotes = answer.quotes.filter((q) => q !== null);
  return (
    <div className="answer" data-status={answer.status} role="status">
      {answer.status === "not_in_document" && (
        <p className="answer-label">
          <span className="pill" data-outcome="missing" aria-hidden /> Not in the contract
        </p>
      )}
      {answer.status === "unverified" && (
        <p className="answer-label">
          <span className="pill" data-outcome="unchecked" aria-hidden /> We could not prove this
        </p>
      )}
      <p>{answer.text}</p>
      {quotes.map((q) => (
        <QuoteButton key={q.start} evidence={q} onShow={() => onShow(q)} />
      ))}
      {answer.read_everything && answer.status !== "answered" && (
        <p className="small">We read the whole contract before saying so.</p>
      )}
    </div>
  );
}
