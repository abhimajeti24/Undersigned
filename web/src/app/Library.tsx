import { TrashIcon, UploadSimpleIcon, UserCircleIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { BRAND } from "../brand";
import { Problem, account, type Listed } from "./api";
import { Link, Trouble, Working, go, longDate, messageOf, plural, useTitle } from "./ui";

type State = { signed_in: boolean; sign_in_open: boolean; contracts: Listed[] };

export function Library() {
  const [state, setState] = useState<State | null>(null);
  const [problem, setProblem] = useState("");
  useTitle(`My contracts | ${BRAND}`);

  const load = useCallback(async () => {
    setProblem("");
    try {
      const me = await account.me();
      setState({ ...me, contracts: me.signed_in ? await account.list() : [] });
    } catch (e) {
      setProblem(messageOf(e));
    }
  }, []);
  useEffect(() => void load(), [load]);

  return (
    <div className="library">
      <header className="bar">
        <a className="wordmark" href="/">
          {BRAND}
        </a>
        {state?.signed_in && <AccountMenu />}
      </header>
      <main>
        {problem && <Trouble retry={load}>{problem}</Trouble>}
        {!state && !problem && <Working>Opening your contracts</Working>}
        {state && !state.signed_in && <Welcome open={state.sign_in_open} />}
        {state?.signed_in && (
          <>
            <h1>{state.contracts.length ? "My contracts" : "Add your first contract"}</h1>
            <Upload />
            {state.contracts.length > 0 && (
              <ul className="contracts">
                {state.contracts.map((c) => (
                  <Row key={c.id} contract={c} onGone={load} />
                ))}
              </ul>
            )}
            {state.contracts.length === 0 && (
              <p>
                Not sure yet? <Link to="/sample">Open the sample</Link> to see a finished one.
              </p>
            )}
          </>
        )}
      </main>
    </div>
  );
}

function Welcome({ open }: { open: boolean }) {
  return (
    <div className="welcome">
      <h1>{open ? "Sign in to check your contract" : "Accounts are not open yet"}</h1>
      <p>
        {open
          ? "An account keeps your contracts private to you, and lets you delete them whenever you like."
          : "You can still try everything on the sample lease. It needs no account."}
      </p>
      <div className="row">
        {open && (
          <a className="btn btn-main" href="/auth/login">
            Sign in
          </a>
        )}
        <Link className={open ? "btn" : "btn btn-main"} to="/sample">
          Open the sample
        </Link>
      </div>
    </div>
  );
}

function Upload() {
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);

  const add = async (file: File | undefined) => {
    if (!file || busy) return;
    setBusy(true);
    setProblem("");
    try {
      const { id } = await account.upload(file);
      go(`/app/c/${id}`);
    } catch (e) {
      setProblem(messageOf(e));
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <section className="upload">
      <label
        className="drop"
        data-over={over}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void add(e.dataTransfer.files[0]);
        }}
      >
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          disabled={busy}
          onChange={(e) => void add(e.target.files?.[0])}
        />
        <UploadSimpleIcon size={28} aria-hidden />
        <span>
          <strong>{busy ? "Reading your PDF" : "Choose a PDF"}</strong>
          <span className="small">{busy ? "This takes a few seconds." : "Or drop it here. A lease or a job offer works best."}</span>
        </span>
      </label>
      {problem && <Trouble>{problem}</Trouble>}
      <p className="small">
        We store your contract so only you can open it. When you check it or ask a question, its text
        goes to Anthropic, whose AI reads it. Anthropic keeps that text for up to 30 days, or longer if its safety checks flag it.
      </p>
    </section>
  );
}

const STATUS: Record<string, string> = {
  working: "Being checked",
  kind: "Waiting for you",
  decisions: "Ready for you to decide",
  done: "Checked",
  failed: "The check did not finish",
};

function Row({ contract: c, onGone }: { contract: Listed; onGone: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <li>
      <Link to={`/app/c/${c.id}`}>
        <strong>{c.name}</strong>
        <span className="small">
          {plural(c.pages, "page")}, {(c.review && STATUS[c.review]) ?? "Not checked yet"}
        </span>
        {c.next_deadline && (
          <span className="next">
            Next date: <time dateTime={c.next_deadline}>{longDate(c.next_deadline)}</time>
          </span>
        )}
      </Link>
      <button
        className="icon-btn"
        aria-label={`Delete ${c.name}`}
        onClick={() => dialog.current?.showModal()}
      >
        <TrashIcon size={20} aria-hidden />
      </button>
      <Confirm
        ref={dialog}
        title={`Delete ${c.name}?`}
        action="Delete it"
        onConfirm={async () => {
          await account.delete(c.id);
          onGone();
        }}
      >
        The contract, its check, your decisions and its dates are deleted now. This cannot be undone.
      </Confirm>
    </li>
  );
}

function AccountMenu() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [problem, setProblem] = useState("");
  return (
    <details
      className="menu"
      onKeyDown={(e) => e.key === "Escape" && (e.currentTarget.open = false)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false;
      }}
    >
      <summary>
        <UserCircleIcon size={22} aria-hidden /> Account
      </summary>
      <div>
        <button
          onClick={() =>
            account.signOut().then(
              () => location.assign("/"),
              (e) => setProblem(messageOf(e)),
            )
          }
        >
          Sign out
        </button>
        <button className="danger" onClick={() => dialog.current?.showModal()}>
          Delete my account
        </button>
        {problem && <Trouble>{problem}</Trouble>}
      </div>
      <Confirm
        ref={dialog}
        title="Delete your account?"
        action="Delete everything"
        onConfirm={async () => {
          await account.remove();
          location.assign("/");
        }}
      >
        Every contract, check, decision and date in it is deleted now, and so is your sign-in. This cannot be undone.
      </Confirm>
    </details>
  );
}

function Confirm({
  ref,
  title,
  action,
  children,
  onConfirm,
}: {
  ref: React.RefObject<HTMLDialogElement | null>;
  title: string;
  action: string;
  children: React.ReactNode;
  onConfirm: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <dialog ref={ref} aria-label={title} onClose={() => setProblem("")}>
      <h2>{title}</h2>
      <p>{children}</p>
      {problem && <Trouble>{problem}</Trouble>}
      <div className="row">
        <button className="btn" onClick={() => ref.current?.close()} disabled={busy} autoFocus>
          Keep it
        </button>
        <button
          className="btn btn-danger"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setProblem("");
            try {
              await onConfirm();
              ref.current?.close();
            } catch (e) {
              // Someone else's delete got there first, which is what the reader wanted anyway.
              if (e instanceof Problem && e.code === "missing") location.reload();
              else setProblem(messageOf(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Deleting" : action}
        </button>
      </div>
    </dialog>
  );
}
