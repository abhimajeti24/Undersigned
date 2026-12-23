# Product

<!-- impeccable:product-schema 1 -->

Anything inferred is marked **(assumed)**.

## Platform

web

## Stack

React, TypeScript and Vite, managed with pnpm (pnpm asked for by the user), served by the existing FastAPI backend. The landing page uses GSAP, Lenis, three.js with React Three Fiber, and Blender assets (asked for by the user).

## Users

People about to sign a home lease or a job offer. They are not lawyers. They have the PDF, a date by which they are expected to sign, and a feeling that something in it matters. **(assumed)** They read it in the evening, on a laptop at home or on a phone, often alone.

Second audience: people hiring AI engineers, who will open the public sample for a minute or two and judge the product and the engineering from that.

## Product Purpose

Help someone understand a contract before they sign it. Upload the PDF and it answers questions, flags risky or missing clauses, compares two versions, and turns notice periods into calendar dates. Success means the person finds the sentence that matters, reads it in place, and decides for themselves.

## Positioning

Every statement is tied to exact words in the user's own document. Ordinary code, not the model, checks that those words are really there. If they are not, the statement is not shown. When the contract does not answer a question, the product says so, and only after reading all of it.

## Operating Context

- The document is a text PDF, up to 10 MB and 150 pages, in English.
- A review takes minutes, not seconds. It keeps its progress, so the tab can be closed and reopened.
- The user confirms the contract type before a review, and keeps or dismisses each finding before it is final.
- The user confirms the start and end dates. Code does the arithmetic. The user approves dates before exporting a calendar file.
- Two versions can be compared. Code finds the differences and the model only explains them.

## Capabilities and Constraints

- Checklists exist for home leases (13 checks) and job offers (15 checks). Questions, comparison and dates work on any contract.
- Not legal advice. It does not say whether a clause is enforceable where the user lives.
- Scanned PDFs and Word files are refused with an explanation.
- At most 25 contracts per user, 60 questions or equivalent per user per day.
- Terms used in the interface: contract, finding, quote, risk, missing, "the contract doesn't say", keep, dismiss.
- Contract text is sent to Anthropic, which keeps it for up to 30 days. Users are told before uploading.
- Undecided: public launch address, pricing (none planned), final trademark check of the name.

## Brand Commitments

- Fonts must not be the usual AI-generated defaults (user).
- The interface must be very intuitive. The landing page must be a showpiece (user).
- Plain English. No hype, no legal scare tactics **(assumed)**.
- Name: "Contract agent" is only a working title. The name used in the interface is set in one place, `web/src/brand.ts`.

## Evidence on Hand

- A public sample lease with a prepared review, labelled as prepared in advance.
- Search benchmark results in `evals/results/`, reproducible from the repository.
- There are no customers, testimonials, press mentions, awards or usage numbers. Do not invent any.
- Nothing has yet been run against the live Claude model. Do not publish accuracy claims until it has.

## Product Principles

1. The user's document is the authority. Everything the product says points back into it.
2. Say "the contract doesn't say" rather than guess.
3. The user decides. The product suggests, shows its evidence, and waits.
4. Show the work while it happens. A long wait must explain itself.
5. Never claim more than has been checked.

## Accessibility & Inclusion

WCAG 2.2 AA. Full keyboard use, visible focus, reduced-motion support, and no meaning carried by colour alone. Users may be tired, worried, or reading in a second language, so sentences stay short.
