---
name: Undersigned
description: Every contract has side effects. A contract reader dressed as a box of medicine.
colors:
  green: "#0e4b36"
  pink: "#f3b9cb"
  pink-soft: "#fbe3ea"
  carton: "#fafcfb"
  foil: "#dfe8e3"
  foil-deep: "#c3d1ca"
  ink: "#10261d"
  muted: "#43594f"
  risk: "#b3154a"
  amber: "#7d4a00"
  ok: "#1c7a4d"
  dark-carton: "#12211b"
  dark-foil: "#0b1612"
  dark-ink: "#e8f2ec"
  dark-risk: "#ff8db0"
typography:
  display:
    fontFamily: "Special Gothic Expanded One, Arial Black, sans-serif"
    fontSize: "clamp(2rem, 4.1vw, 3.9rem)"
    fontWeight: 400
    lineHeight: 1.02
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "Special Gothic Variable, Arial Narrow, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 700
    lineHeight: 1.15
  body:
    fontFamily: "Atkinson Hyperlegible Next Variable, Verdana, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  container: "6px"
  control: "99rem"
components:
  button-main:
    backgroundColor: "{colors.green}"
    textColor: "{colors.carton}"
    rounded: "{rounded.control}"
    padding: "0 1.6rem"
    height: "3.25rem"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.green}"
    rounded: "{rounded.control}"
  sheet:
    backgroundColor: "{colors.carton}"
    rounded: "{rounded.container}"
---

# Design

## Overview

A contract, like a medicine, helps you and has side effects, and the side effects are printed small on a folded sheet that nobody reads. The whole look comes from that packet: a green and pink carton, silver foil, two-colour capsules and a leaflet.

The product and the landing page share one set of tokens, [web/src/tokens.css](web/src/tokens.css). They use the idea at different strengths. The landing page is the packet itself, in 3D. In the product it shrinks to the capsule icons, the pack on the list of contracts, and the foil background, because people there are reading a lease and want the lease to be the loudest thing on the screen.

## Colors

- **Green** is the carton. It fills main buttons and the top bar, and colours large headings on the landing page.
- **Pink** is the capsule shell. It fills the hero and marks the words that a finding quotes.
- **Risk** (`#b3154a`) is the filled half of the capsule. It means "this can hurt you". Two smaller uses follow from that: the button that deletes something, and the icon on a message that something failed. Never use it for decoration.
- **Foil** is the table everything lies on; **carton** is the paper.
- The landing page is always light, because it is a printed object. The product follows the system setting. In the dark, main buttons turn pink and `risk` gets lighter so that it still reads.

Colour never carries meaning by itself. Each outcome has its own capsule shape as well: filled, half filled, dashed outline (missing), split tablet (fine), hatched (could not check).

## Typography

Three families, each with one job.

- **Special Gothic Expanded One** is the lettering on the box. Landing headings, brand name and the panels of the unfolded box. Never for reading text.
- **Special Gothic** is the small print, made large. Labels, findings and headings in the product.
- **Atkinson Hyperlegible Next** is for reading. It was drawn for people with low vision, which suits a product about text that is hard to read.

On the landing page the size of a finding shows how serious it is. That rule belongs to the "Possible side effects" leaflet and is stated there.

## Layout

- Side margin: `clamp(1.25rem, 5vw, 5rem)`. Space between landing sections: `clamp(5rem, 11vw, 9.5rem)`.
- No two landing sections share a layout: pinned pack, unfolding leaflet, one large sheet, full-width photograph, sliding comparison, calendar of dots, unfolded box, closing picture.
- Under 860 px everything becomes one column. In the product the page and the findings become two views with a switch.
- Text is limited to about 46 characters a line next to a picture and 60 elsewhere.

## Elevation & Depth

Flat colour on flat colour. Real depth comes only from the 3D objects and their shadows. Interface panels have no shadows; they are told apart by carton on foil.

## Shapes

Anything you press is a capsule. Anything that holds something has a 6 px corner. There are no other radii.

## Components

- **Buttons.** One filled button in a view, others outlined. They shrink to 0.97 when pressed. The landing page has two labels only: "Open the sample" and "Check my contract".
- **Capsule icon.** 26 by 13 px, one per finding. See Colors for its states.
- **Pack.** On the list of contracts, each contract is a strip of pockets, one for every check that was made.
- **Mark.** Pink behind the quoted words on the page image, blended with `multiply` so the ink stays black.
- **3D pack** ([web/src/landing/Pack.tsx](web/src/landing/Pack.tsx)). It loads after the still picture and replaces it. Scrolling turns it over and pushes the capsules out. It draws a frame only when something moves.
- **Leaflet.** Five strips of the real page image, folded with CSS.

### Movement

Each movement shows something the words say: the pack turns because the risks were behind the foil, the leaflet unfolds because the trouble was inside, the days fill up to the date you must act. With "reduce motion" on there is no smooth scrolling, no pinning and no 3D, and every section shows its final state. Without WebGL the still picture stays.

### Pictures

Every picture was made in this project. The capsule pack, the close-up and the carton are Blender renders from [web/art/pack.py](web/art/pack.py), with their print from [web/art/print.html](web/art/print.html). The lease pages are the real sample PDF drawn by the product's own code ([scripts/build_sample.py](scripts/build_sample.py)). `web/public/og.jpg` is a screenshot of the hero at 1200 by 630.

## Do's and Don'ts

- Do show the exact words of the contract next to every claim about it.
- Do write for someone who has never read a lease closely: "leaving early", not "early termination".
- Do keep numbers on the landing page equal to the sample. `tests/test_landing.py` checks them.
- Don't invent customers, ratings, prices or results.
- Don't write error messages in risk red. The words stay in ink and say what to do next.
- Don't put small labels above headings, number the sections, or tell people to scroll.
- Don't use long dashes in anything a visitor reads.
- Don't add a second medical joke where one is enough. The box panels already carry several.
