import { ArrowLeftIcon, FilePdfIcon, MagnifyingGlassMinusIcon, MagnifyingGlassPlusIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import type { Client, Evidence, Finding } from "./api";
import { isPhone } from "./ui";

export type Mark = { key: string; evidence: Evidence; tone: Finding["severity"] | "ok" };
export type Shown = { contract: string; evidence: Evidence | null } | null;

export type Version = { id: string; name: string; pages: [number, number][] };

const ZOOMS = [1, 1.3, 1.7, 2.2];

/** The contract's own pages, with the chosen words marked on them. */
export function Reader({
  client,
  versions,
  viewing,
  marks,
  shown,
  onPick,
  onView,
  onBack,
}: {
  client: Client;
  versions: Version[];
  viewing: string;
  marks: Mark[];
  shown: Shown;
  onPick: (key: string) => void;
  onView: (contract: string) => void;
  onBack: () => void;
}) {
  const { id: contract, name, pages } = versions.find((v) => v.id === viewing) ?? versions[0]!;
  const scroller = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(() => (isPhone() ? 2 : 0)); // a whole page is too small to read on a phone
  const chosen = shown?.contract === contract ? shown.evidence : null;

  useEffect(() => {
    const box = chosen?.boxes[0];
    const area = scroller.current;
    if (!box || !area) return;
    const sheet = area.querySelectorAll<HTMLElement>(".sheet")[box[0]];
    if (!sheet) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    area.scrollTo({
      top: sheet.offsetTop + box[2] * sheet.offsetHeight - area.clientHeight * 0.3,
      left: sheet.offsetLeft + box[1] * sheet.offsetWidth - area.clientWidth * 0.12,
      behavior: still ? "instant" : "smooth",
    });
  }, [shown, chosen, zoom]);

  return (
    <section className="reader" aria-label="The contract">
      <div className="reader-bar">
        <button className="btn btn-quiet reader-back" onClick={onBack}>
          <ArrowLeftIcon size={18} aria-hidden /> Back
        </button>
        {versions.length > 1 ? (
          <div className="versions" role="group" aria-label="Version on show">
            {versions.map((v) => (
              <button key={v.id} aria-pressed={v.id === contract} onClick={() => onView(v.id)}>
                {v.name}
              </button>
            ))}
          </div>
        ) : (
          <span className="reader-name">{name}</span>
        )}
        <button
          className="icon-btn"
          aria-label="Zoom out"
          disabled={zoom === 0}
          onClick={() => setZoom(zoom - 1)}
        >
          <MagnifyingGlassMinusIcon size={20} aria-hidden />
        </button>
        <button
          className="icon-btn"
          aria-label="Zoom in"
          disabled={zoom === ZOOMS.length - 1}
          onClick={() => setZoom(zoom + 1)}
        >
          <MagnifyingGlassPlusIcon size={20} aria-hidden />
        </button>
        <a className="icon-btn" href={client.file(contract)} target="_blank" rel="noreferrer" aria-label="Open the PDF">
          <FilePdfIcon size={20} aria-hidden />
        </a>
      </div>
      <p className="sr-only" role="status">
        {chosen ? `Showing page ${chosen.page + 1}` : ""}
      </p>
      <div className="pages" ref={scroller} tabIndex={0} role="region" aria-label="Pages">
        {pages.map(([width, height], number) => (
          <figure className="sheet-holder" key={contract + number} style={{ width: `calc(min(100%, 54rem) * ${ZOOMS[zoom]})` }}>
            <div className="sheet" style={{ aspectRatio: `${width} / ${height}` }}>
              <img
                src={client.page(contract, number, zoom > 1 ? 2000 : 1400)}
                alt={`Page ${number + 1} of the contract`}
                loading={number < 2 ? "eager" : "lazy"}
              />
              {marks.map((m) => {
                const first = m.evidence.boxes[0];
                return (
                  m.tone !== "ok" &&
                  first?.[0] === number && (
                    <span
                      key={m.key}
                      className="page-flag"
                      data-severity={m.tone}
                      style={{ top: `${first[2] * 100}%` }}
                      onClick={() => onPick(m.key)}
                    />
                  )
                );
              })}
              {marks.flatMap((m) =>
                m.evidence.boxes
                  .filter((b) => b[0] === number)
                  .map((b, i) => (
                    // A shortcut for the mouse. The same thing is a real button in the panel.
                    <span
                      key={m.key + i}
                      className="mark"
                      data-tone={m.tone}
                      style={place(b)}
                      onClick={() => onPick(m.key)}
                    />
                  )),
              )}
              {chosen?.boxes
                .filter((b) => b[0] === number)
                .map((b, i) => (
                  <span key={`${chosen.start}-${i}`} className="highlight" style={place(b)} />
                ))}
            </div>
            <figcaption>
              Page {number + 1} of {pages.length}
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

const place = ([, x0, y0, x1, y1]: Evidence["boxes"][number]) => ({
  left: `${x0 * 100}%`,
  top: `${y0 * 100}%`,
  width: `${(x1 - x0) * 100}%`,
  height: `${(y1 - y0) * 100}%`,
});

/** The exact words, as a button that shows them on the page. */
export function QuoteButton({
  evidence,
  short,
  onShow,
}: {
  evidence: Evidence;
  short?: boolean;
  onShow: () => void;
}) {
  return (
    <button className="quote" data-short={short} onClick={onShow}>
      {!short && <q>{evidence.text}</q>}
      <span className="quote-place">Show on page {evidence.page + 1}</span>
    </button>
  );
}
