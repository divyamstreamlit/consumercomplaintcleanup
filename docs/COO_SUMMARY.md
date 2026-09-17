# OAG Entity Cleaner — summary for the Chief Operating Officer

**Prepared for:** the 17 September 2026 review
**Status:** prototype, evaluated on synthetic data only. Not in production.

---

## What the tool does

Consumers and tenants type business names and addresses into the complaint form
by hand, so the same business reaches the office a dozen different ways — "CVS,"
"cvs pharmacy #402," "the CVS on 14th," "C.V.S." The tool reads a spreadsheet of
those entries and returns the same spreadsheet with two columns added: a
suggested standardised name and address, and a flag saying how confident it is.

It does not decide anything. A person does.

## What it will not do, by construction

| | |
|---|---|
| **Overwrite a record** | Never. Every original column travels through untouched. The tool adds columns beside them. |
| **Invent a business** | Never. Every identifier it returns comes from a public DC registry. Even the optional external lookup cannot mint one — a result becomes an identifier only if it independently re-matches a real registry row, and that path is capped below the tool's highest confidence. |
| **Edit case records** | It has no connection to the case management system. It reads a spreadsheet and hands one back. |
| **Assert a corporate relationship** | The data model reserves a field for corporate family. That field is empty on all 81,195 relationship rows, because a shared address or a shared registered agent is not proof of common control. |

## How it handles being wrong

Four confidence flags carry every result, and two of them exist only so the tool
can decline:

- **HIGH** — a confident registry match; safe to accept in bulk.
- **MEDIUM** — a candidate it will not assert; a person glances at it.
- **REVIEW** — two candidates too close to separate; a person decides.
- **NO_MATCH** — nothing it will stand behind; the entry is left alone.

The design bias runs toward admitting "no match" over asserting a wrong one. In
the demonstration, an address missing its quadrant returns no answer at all — the
tool reports that two different buildings match, names both, and declines to
choose between them.

**Accountability sits with the reviewer.** The tool proposes; a person disposes.
Every decision is recorded against the person who made it, so the audit trail is
a real one.

## What is measured, and what is not

Measured, and enforced automatically before any change can be committed:

| | |
|---|---:|
| Automated tests | 816 |
| Frozen regression cases, each a named failure it must not repeat | 200 / 200 |
| Recorded measurements, one per change | 95 |
| Businesses in the reference registry | 19,053 |

**Staff time saved is not measured, and no figure should be quoted.** What is
measured is the share of entries resolving without a person. Hours saved is a
different claim and it has not been established. An estimated time-saving figure
was built into an earlier version of this tool and removed in July 2026 precisely
because it had no measured basis.

## Data handling today

The tool runs on a single laptop with no network connection required. All
reference data consists of local snapshots of public DC government downloads —
business licences from DLCP and the rental registry from DHCD — not live queries.
Two optional external lookups exist; both are off by default and the reviewer
application calls neither.

**This version has never been run on real complaint data.** Every evaluation set
is synthetic. That establishes that the approach works; it does not establish
production readiness.

Before live use, OAG IT must assign a system owner and decide hosting, access,
transport protection, retention, backups and permitted outbound services. Those
decisions are listed in the companion page prepared for IT.

## What was found this month, on residential

DC's rental registry records 2,535 distinct property manager names. Running the
tool's existing name function over them reduces that to 2,139 — **239 companies
are currently recorded as 635 separate parties.** One firm appears eight different
ways in the city's own registry.

A complaint pattern against a large property manager therefore cannot assemble
today, because the office has no single name to count against.

**One limit belongs beside that finding.** Greystar appears in the registry
exactly once. Cleaning up spellings will not find the rest, because their
properties are registered under property-specific companies. Linking those
companies to a corporate parent is a different problem, it is not built, and
building it needs record sources the tool does not currently read — Recorder of
Deeds, property tax records and corporate beneficial-owner filings.

The 239 merges above have not yet been independently audited. The equivalent work
on the business side is measured at a 0.47% wrong-merge rate against reviewed
labels; no such reviewed set exists for housing yet, and creating one is part of
what is being proposed rather than something already done.

## What is being asked for

1. **A controlled pilot on real data** — a de-identified or sandbox export of
   respondent business fields only. No consumer details, no complaint narratives,
   no attachments.
2. **Seven answers from IT** about the Salesforce record model, which convert a
   provisional design into an exact mapping.
3. **Scope to close the ownership gap** — the work that turns manager names into
   the corporate families behind them.

---

*Maintainer: Divyam Sharma. Companion documents: `IT_DATA_FLOW.md` (data flow and
deployment decisions), `OAG_IT_DISCOVERY_QUESTIONS.md` (the full discovery list).*
