---
name: Undersigned
description: The real contract on a desk, and one yellow that always means "read this".
colors:
  paper: "#fcfdfe"
  desk: "#e6eaf0"
  edge: "#c3cad6"
  line: "#d3d9e3"
  ink: "#131a2b"
  muted: "#4a5468"
  mark: "#ffdc4e"
  mark-soft: "#fff1b5"
  risk: "#c22a1a"
  ok: "#1d6b4a"
  dark-paper: "#18202f"
  dark-desk: "#0f1520"
  dark-ink: "#e9edf5"
  dark-muted: "#aab4c6"
  dark-risk: "#ff9a8a"
  dark-ok: "#74d3a4"
typography:
  display:
    fontFamily: "Special Gothic Condensed One, Arial Narrow, sans-serif"
    fontSize: "clamp(2.75rem, 5.2vw, 5.25rem)"
    fontWeight: 400
    lineHeight: 0.96
    letterSpacing: "-0.012em"
  headline:
    fontFamily: "Special Gothic Variable, Arial Narrow, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.25
  body:
    fontFamily: "Atkinson Hyperlegible Next Variable, Verdana, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  all: "3px"
components:
  button-main:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.all}"
    padding: "0 1.5rem"
    height: "3.25rem"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.all}"
  mark:
    backgroundColor: "{colors.mark}"
    textColor: "{colors.ink}"
---

# Design

## Overview

The contract itself is the picture. Someone hands you a lease with a flag that says SIGN HERE; Undersigned puts other flags on it, at the lines to read first. Nothing on the screen pretends to be something else, so there is no theme to keep up: paper, ink, a highlighter and page flags are what people really use on a contract.

The product and the landing page share one set of tokens, [web/src/tokens.css](web/src/tokens.css). The landing page shows the sample lease in 3D. The product is quieter, because there the person's own contract is the loudest thing on the screen.

## Colors

- **Mark** is the highlighter. It means "read this" and is used for nothing else: quoted words, page flags, the date you must act by, and the fields behind the first and last screen of the landing page, where the whole page says "read here".
- **Risk** is the red of the SIGN HERE flag and of the clauses that could cost the most. In the product it also marks a button that deletes something and the icon of a failed step. Never use it for decoration.
- **Ok** and the pale green on changed clauses mean "better for you" or "fine".
- **Desk** is the surface, **paper** lies on it. **Muted** is for secondary text and passes AA on both.
- The landing page is always light. The product follows the system setting. In the dark, main buttons become light on dark, and quoted words keep their yellow with dark ink.

Colour never carries meaning alone. A flag also has a length: long for a clause that could cost a lot, shorter for one worth raising, shortest for good to know. A dashed outline means missing from the contract, a check mark means fine, a minus means the contract doesn't mention it, stripes mean it could not be checked.

## Typography

- **Special Gothic Condensed One** for large headings and the brand name. Never for reading text.
- **Special Gothic** for headings in the product, findings, labels and buttons.
- **Atkinson Hyperlegible Next** for reading. It was drawn for people with low vision, which suits a product about text that is hard to read.

In the list of findings on the landing page, the size of a sentence shows how serious the clause is.

## Layout

- Side margin: `clamp(1.25rem, 5vw, 5rem)`. Space between landing sections: `clamp(5rem, 11vw, 9.5rem)`.
- No two landing sections share a layout: the lease in 3D, findings with flags on both edges of the screen, a full-width screenshot, two drafts under a slider, a year of days, a sheet with numbered clauses, the closing picture.
- Under 860 px everything becomes one column. In the product the page and the findings become two views with a switch.
- Text is limited to about 44 characters a line in landing sections and 60 elsewhere.

## Elevation & Depth

Shadows belong to paper: pages lie on a desk and cast one. Panels, buttons and fields have none.

## Shapes

One corner radius, 3 px, on everything that has a corner. Page flags have square ends.

## Components

- **Buttons.** One filled button in a view, others outlined. They move down one pixel when pressed. The landing page has two labels only: "Open the sample" and "Check my contract".
- **Flag** (`Flag` in [web/src/app/ui.tsx](web/src/app/ui.tsx)). One for each check, in the list, in the overview and on the edge of the page next to the clause.
- **Overview.** The number of checks for each outcome, at the top of the findings.
- **Mark.** Yellow behind the quoted words on the page image, blended with `multiply` so the ink stays black.
- **The lease in 3D** ([web/src/landing/Lease.tsx](web/src/landing/Lease.tsx)). Real pages of the sample, marked at the positions that the product stored. It draws a frame only when something moves.

### Movement

Each movement shows something the words say. The stack comes apart because the clauses are spread over its pages, the marker runs over each clause as its name appears in the list, the camera goes to the one line that causes the trouble, the days run out until the date to act, and our own terms get the same marker. With "reduce motion" on there is no smooth scrolling and no 3D, and every section shows its final state. Without WebGL the same scene is shown as three pictures.

### Pictures

Every picture was made in this project. The lease pages are the sample PDF drawn by the product's own code ([scripts/build_sample.py](scripts/build_sample.py)). The three pictures of the scene are screenshots of it on a transparent background, 1440 by 900 at 1.5 times and 390 wide at twice the size. The closing picture is a Blender render from [web/art/unsigned.py](web/art/unsigned.py). `ask.webp`, `ask-phone.webp` and `docs/images/review.webp` are screenshots of the running product with the sample open. `web/public/og.jpg` is a screenshot of the first screen at 1200 by 630. Take them again when the look changes.

## Do's and Don'ts

- Do show the exact words of the contract next to every claim about it.
- Do write for someone who has never read a lease closely: "leaving early", not "early termination".
- Do keep the landing page equal to the sample. `tests/test_landing.py` checks its counts, quotes, dates and titles.
- Don't use yellow for anything that is not worth reading first.
- Don't dress the product up as another object. The contract is the only prop.
- Don't invent customers, ratings, prices or results.
- Don't write error messages in red. The words stay in ink and say what to do next.
- Don't put small labels above headings, number the sections, or tell people to scroll. The numbered terms are the exception, because they are a contract.
- Don't use long dashes in anything a visitor reads.
