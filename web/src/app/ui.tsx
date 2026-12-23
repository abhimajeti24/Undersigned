import { WarningCircleIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { Problem, type Finding } from "./api";

// Addresses. Three screens do not need a router library.

const changed = "undersigned:navigate";

export function go(to: string, replace = false) {
  history[replace ? "replaceState" : "pushState"](null, "", to);
  dispatchEvent(new Event(changed));
}

export function useAddress(): URL {
  const href = useSyncExternalStore(
    useCallback((update) => {
      addEventListener("popstate", update);
      addEventListener(changed, update);
      return () => {
        removeEventListener("popstate", update);
        removeEventListener(changed, update);
      };
    }, []),
    () => location.href,
  );
  return new URL(href);
}

export function Link({ to, ...rest }: { to: string } & React.ComponentProps<"a">) {
  return (
    <a
      {...rest}
      href={to}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
        e.preventDefault();
        go(to);
      }}
    />
  );
}

export const isPhone = () => matchMedia("(max-width: 899px)").matches;

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}

export const messageOf = (e: unknown) =>
  e instanceof Problem ? e.message : "Something went wrong. Please try again.";

export function Trouble({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return (
    <div className="trouble" role="alert">
      <WarningCircleIcon size={22} weight="fill" aria-hidden />
      <p>{children}</p>
      {retry && (
        <button className="btn btn-quiet" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Working({ children }: { children: ReactNode }) {
  return (
    <p className="working" role="status">
      <span className="working-pill" aria-hidden />
      {children}
    </p>
  );
}

export const longDate = (day: string) =>
  new Date(`${day.slice(0, 10)}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "long",
    year: "numeric",
  });

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// The pill pack: one pocket per check. A pill that matters is pink, a fine one is green, and a
// clause the contract leaves out is an empty pocket.

const SAYS: Record<Finding["outcome"], string> = {
  risk: "worth a look",
  missing: "missing from the contract",
  unchecked: "could not be checked",
  ok: "looks fine",
  not_covered: "not mentioned, which is normal",
};

export function PillPack({
  findings,
  selected,
  dismissed,
  onPick,
}: {
  findings: Finding[];
  selected: string | null;
  dismissed: (id: string) => boolean;
  onPick: (finding: Finding) => void;
}) {
  const groups = [...new Set(findings.map((f) => f.group))];
  return (
    <div className="pack" role="group" aria-label="All checks">
      {groups.map((group) => (
        <div className="pack-row" key={group} role="group" aria-label={group}>
          <span className="pack-name" aria-hidden>
            {group}
          </span>
          <span className="pack-pockets">
            {findings
              .filter((f) => f.group === group)
              .map((f) => (
                <button
                  key={f.check_id}
                  className="pocket"
                  data-outcome={dismissed(f.check_id) ? "dismissed" : f.outcome}
                  data-severity={f.severity}
                  aria-pressed={selected === f.check_id}
                  aria-label={`${f.title}: ${SAYS[f.outcome]}`}
                  title={f.title}
                  onClick={() => onPick(f)}
                >
                  <span className="pill" />
                </button>
              ))}
          </span>
        </div>
      ))}
    </div>
  );
}
