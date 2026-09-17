# Fluency — the document to speak from

For the 17 September presentation, to the sponsor with the **COO** and the
**Head of IT** present. Not slides and not a README. Read it beforehand; hold
it while you stand.

Three conventions. **Bold monospace** is what you type into the app. Quoted
blocks are the tool's own words, verbatim — say them as written or let the
screen say them. Bracketed notes are for you, never out loud.

The two extra people in the room change the narration, not the material. Each
arrives with one question — the COO's is *what happens when it's wrong and who
is accountable*, IT's is *what does it touch and who maintains it* — and both
are answered by properties the tool already has. So the demo runs once, and
their answers are folded into it as you go rather than saved for a section at
the end.

---

## Before the room is watching

Launch the app and spend one throwaway lookup. The server needs **15–20
seconds** from launch before it answers on 8501, and the residential index is
built on the first lookup rather than at boot, so the first search of the day
costs a further **~10 seconds** and shows `Running residential_index(...)`
while it works. Neither delay is a fault, and neither should happen in front of
an audience.

If the app will not start, `output/demo_capture/demo_capture.html` holds all
eight rows as they rendered on 2026-09-14 — every count, every message
verbatim. It opens from `file://` with no server. It is a fallback, not a
substitute: nothing in it recomputes, and the quadrant refusal below is worth
far more live. Do not put that file on a shared screen carelessly; it carries
real residents' names beside their unit numbers, which is why it lives under
gitignored `output/`.

---

## 1. The opening — uniformity, then the limit

*(about three minutes)*

Open in her words, not yours. `README.md` quotes the ask:

> "I think AI is helpful in case management, and making sure there are uniform
> entries — it is very useful in tasks that take humans a lot of time, or where
> manual entry opens up a lot of errors — for mediation/CTR — this is with the
> manual entry of business names or addresses in the complaint form — I'd like
> to use AI to clean up these entries, create uniformity, and make the data we
> have more usable/relevant."

Uniformity is the ask, and uniformity is what to lead with. Counting how many
complaints target one business is a consequence of uniform entries, not the
promise — so let it arrive later, as a benefit, rather than opening on it.

Then the problem in one breath. The same business reaches the complaint system
a dozen ways — "CVS," "cvs pharmacy #402," "the CVS on 14th," "C.V.S." —
addresses arrive with missing ZIPs, abbreviations and typos, and because
entries are not uniform, staff reconcile records by hand.

Then what the tool is, in one sentence: **it takes a spreadsheet of raw
complaint entries and returns the same spreadsheet with a suggested
standardised name and address added, plus a flag saying how sure it is.** It
never overwrites what was typed. A person decides.

**Now say the limit, before anyone asks for it.** This is the hinge of the
whole talk, so say it early and say it plainly:

> The storefront registry behind this deliberately excludes residential rental
> housing. The revised filter excludes 37,007 licences, 52.5% of September's
> active business licences, and that September registry is the one this demo
> runs on. So a
> tenant complaint will not resolve against it. There is a separate residential
> lane, and it finds the building and shows you who is on record there; it does
> not name a responsible party. I'll show you both, and I'll show you the
> limit working.

[Section 4 gives this its full treatment. Saying it here first is deliberate:
a limit named first reads as rigour, and the same limit discovered later by IT
retroactively discredits everything shown beside it.]

---

## 2. What it does, at the level of the four flags

*(about four minutes — no typing yet)*

The whole design sits in four confidence flags, and the flags are the honest
part of the tool. Give them as a set, because their shape is the argument:

| flag | what it means | what the reviewer does |
|---|---|---|
| **HIGH** | a confident registry match | safe to accept in bulk |
| **MEDIUM** | a candidate it will not assert | a quick glance |
| **REVIEW** | two candidates too close to separate | a human decides |
| **NO_MATCH** | nothing it will stand behind | left alone |

The sentence to land: **the design bias is toward admitting "no match" over
asserting a wrong one.** Everything in the demo after this is that sentence
being demonstrated rather than claimed.

Two of those flags exist only because the tool declines. `REVIEW` fires when
the top two candidates are closer than the tie gap — the tool has a best guess
and refuses to call it a match. `NO_MATCH` returns the cleaned input rather
than a business. Neither is a failure state; both are the product.

[If asked where the flags live: `src/clean_names.py:390-403`, all four in one
function. MEASURED.]

---

## 3. The worked examples

*(about fifteen minutes — this is the centre of the hour)*

Every input below was typed into the real app and the result read off the page
on 2026-09-13, then re-verified in a real browser on 2026-09-14. Type these and
nothing else. An unrehearsed address is more likely to produce an empty state
than a lead, and explaining that live costs more than it gains.

### 3a. The common case

Type **`Park View Apartments`** with **`1711 Massachusetts Ave NW`**.

The storefront lane answers: **MEDIUM**, entity `B9e528c0adf0b`, suggested name
`CAMBRIDGE APARTMENTS LIMITED PARTNERSHIP`.

Two things in that result will draw a question, so volunteer both rather than
waiting. **The suggested name is not the name that was typed** — that is
MEDIUM working, not failing. The tool has a candidate it will not assert, and
accepting or rejecting it is the reviewer's call, which is the entire point of
the screen. **And the residential lane did not run**, even though the address
is a residential building, because a resolved storefront entity suppresses it
by design. This lane fills the registry-excluded gap; it does not compete with
a match the registry already made.

[MEASURED at `app.py:411` — the routing test is literally
`is_residential_complaint(row) and not has_resolved_entity`.]

### 3b. The refusal — the strongest thirty seconds

Type the name **`my landlord`** with the address **`1010 Massachusetts Ave`**.

[The name matters. The lane routes on a declared category or a
residential-sounding name and never on the address alone, so a blank name sends
every one of these to the storefront lane instead. MEASURED at
`src/residential.py:788`.]

The tool returns no leads, and says why:

> No quadrant was given. The residential source holds this address as
> **1010 MASSACHUSETTS AVE NE** and **1010 MASSACHUSETTS AVE NW** —
> different buildings. Add the quadrant and search again…

Stop here. Do not rush past it. Say what just happened:

> It has two candidate buildings, it will not pick one, and it names both so
> you can. A tool that guessed a landlord from an incomplete address is exactly
> the failure this lane is built to avoid.

Then add **`NW`** and search again, and the leads appear.

That pair is the claim this project makes, demonstrated rather than asserted.
The refusal is not the tool failing before it succeeds — the refusal *is* the
feature, and the second search only proves the refusal was about the address
and not about the data.

[If asked whether both buildings are real: yes. MEASURED — the residential
source holds 19 records under `1010 MASSACHUSETTS AVE NW` and 3 under
`1010 MASSACHUSETTS AVE NE`.]

[Worth knowing, not worth saying unprompted: until 2026-09-13 this same input
claimed no party matched the property — a claim about the data, for a building
the data holds under both quadrants. It was on the risk list for that reason.
It is on the script now.]

### 3c. What a lead actually looks like

Type **`my landlord`** with **`945 Florida Ave NW`**.

[**This address replaced `1711 Massachusetts Ave NW` on 2026-09-17, and the
reason is not cosmetic.** The old address returns hundreds of leads, and most
of the parties behind them are natural persons — real residents' names beside
their unit numbers, projected on a shared screen, in a meeting attended by the
COO. The data is public and the disclosure is lawful, but the optics are
avoidable. `945 Florida Ave NW` returns six parties and **every one of them is
a company**. MEASURED 2026-09-17: of all quadrant-bearing addresses in the
residential index carrying between 6 and 40 parties, exactly two have no
natural person among them. This is one; `310 Hamilton St NW` is the other.]

Property leads appear — the parties on record at that building, with role and
source. Say "many leads" rather than a count. **Do not read the number out**:
lead counts move whenever the sources are rebuilt, and a number said out loud
is a number that can be wrong in front of the room.

**This screen now makes the residential argument for you, so point at it.**
One owner appears three ways — `Atlantic Residential C LLC`,
`Atlantic Residential C,` and `Atlantic Residential C, LLC (900W)` — across two
different public sources. That is the same defect the storefront tool was built
to fix, sitting in housing data, visible without commentary. `JBG SMITH
Management Services, L.L.C.` is the property manager, and it is a name the room
will recognise.

The sentence that has to go with this screen, every time:

> These are leads, not a finding. They are what the housing licence records
> say about this property. They are not proof of ownership, not a claim about
> who is responsible, and not a resolution of the case.

**`310 Hamilton St NW` is the backup**, verified live on 2026-09-17 and also
free of personal names. It shows the same defect from a different angle: one
registered agent filed as both `CT Corporation System` and `CT CORPORATION`,
and `Hamilton Street Partnership LLC` recorded once in the rent registry and
once in the licence file.

`2125 14th St NW` and `1000 New Jersey Ave SE` still work, but both return
residents' names — treat them as emergency-only, and say what is on screen if
you have to use one.

### 3d. The empty state, on purpose

Type **`my landlord`** with **`99999 Nonexistent Ave`**.

> No party in the local residential source matched this property. This remains
> a manual research item.

This is on the script to prove the previous messages are evidence-driven rather
than decoration. The tool distinguishes *I have two candidates and won't choose*
from *I have nothing* — and says so differently in each case.

[`1010 Vermont Ave` is the fourth empty-state input if you want it. It names
`1010 VERMONT AVE NW` and reads identically to the common case, which is the
point: the reviewer's next action is the same either way.]

---

## 4. Where it breaks — say these before they find them

*(about five minutes; this section is why the room should trust the rest)*

Name every one of these yourself. A limit you name is rigour; the same limit
found by the Head of IT halfway through is a retraction.

**Tenant complaints do not resolve, by construction.** The revised builder uses
`BUSINESSACTIVITY` to exclude **37,007 housing rows, 52.5% of September's 70,429
active Business Licences**. The demo runs on that September registry, adopted
2026-09-16. This is a settled scope boundary and not a backlog item: removing
the exclusion was tried on 2026-07-28, degraded matching broadly, was reverted
the same day, and the item was dropped outright on 2026-08-15. The residential
lane exists because of this exclusion, and it is lead-only for the same reason.

**A glued unit number breaks a lookup.** An address typed with the unit welded
to the quadrant — `SE304` — fails almost always. If someone in the room types
their own apartment that way, it will fail. Better to say so now than to watch
it happen.

**At a dense property, the leads come back unordered.** The lane shows you
every party on record at the building; it does not rank them, and it cannot
tell you which one is most likely responsible. On a large building that means
a list to work through rather than an answer. Ranking parties is a research
problem — the brief's own conclusion is that measuring it would need 50 to 100
attorney-adjudicated cases, which do not exist — so the lane is lead-only by
design rather than by omission. [INHERITED from `TASK_TENANT1` §3.2 and not
re-measured; say the limitation, not a candidate count.]

**It is not running on real complaint data.** Every evaluation set is
synthetic. This version establishes that the approach works; it does not
establish production readiness.

**The time saving is not measured.** Say this even though it is the one thing
a COO most wants a number for — and especially because of that. A fabricated
"Est. Review Hours Saved" statistic was built into this app and removed on
2026-07-27 precisely because it had no measured basis. What is measured is the
share of rows that resolve without a human. What is not measured is hours
saved. **Do not invent one in the room.** With a COO present, an unmeasured
efficiency claim is the single highest-cost mistake available.

**Local does not mean no network, once it is hosted.** Today the app runs on
this laptop and the browser reaches it over localhost, so no complaint text
crosses a network. Host it on a shared server and browser-to-host traffic
becomes a real boundary. That is a hosting decision for IT, and the honest
framing is that this page describes application code, not a packet capture.

---

## 5. The tenant limitation, in full

*(about four minutes — the version for when it is questioned)*

You have already named it in the opening. This is the version with the
denominator, for when "more than half" gets challenged.

The revised builder reads DC's Basic Business Licence export and selects
`LICENSESTATUS = Active` and `LICENSETYPE = Business License`. September has
**70,429** such rows. The shared `BUSINESSACTIVITY` rule classifies **37,007 as
housing (52.5%)**. The old July subtype rule selected **36,999 of 68,205
(54.2%)**, comprising 31,820 residential and 5,179 transient licences. September
no longer publishes those subtype fields, so those components remain historical.

The September derivation reads
`data/raw/incoming_2026-09-16/DC_Basic_Business_Licenses.csv`. The guard in
`tests/test_data_flow_claims.py` reruns the production rule and checks all four
documents against the result. It does not embed the expected count.

| September measurement | Housing licences | Active Business Licences | Share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Measured from the 2026-09-16 BBL export using the shared `BUSINESSACTIVITY`
housing rule. Eight blank-activity rows are quarantined separately and remain
in the denominator. **The shipped registry now uses this September data**
(19,053 rows, adopted 2026-09-16), so the September figures above are the
current ones and the July column is provenance. Adoption moved Tier A from
201/201 to 198/201 as a deliberate, explained baseline move. Re-pointing two
guardrail rows the same day brought it to 200/201, and deleting a third — `C028`,
by owner decision — set the frozen set at 200 rows. Tier A is **200/200**. All
three rows are documented in `docs/tasks/TASK_11_registry_adoption.md`, and none
was a code defect.

The consequence, stated plainly because the sponsor's office is Consumer **and
Tenant** Response: tenant and rental complaints are outside this registry's
coverage and will not resolve there. The residential lane answers a narrower
question — *which building is this, and who is on record at it* — and hands the
reviewer an explicit choice rather than an answer.

If the follow-up is *why not just include them*: it was tried and measured.
The larger, more heterogeneous registry degraded candidate ranking broadly, not
only on housing-shaped queries.

---

## 6. Their questions, and the answers

*(about ten minutes; every answer below was verified against the code on
2026-09-11 and re-verified on 2026-09-14)*

### The COO

**Can it corrupt a record?** No. It never overwrites an entry. It adds a
suggested name, a suggested address and a confidence flag, and a person
decides. Every original column travels through untouched.

**Can it invent a business that does not exist?** No. Every `entity_id` it
returns comes from the registry. Even the external API path cannot mint one —
a Foursquare hit becomes an `entity_id` only if it independently re-matches a
real registry row, and that path is capped at `MEDIUM` and never `HIGH`.
MEASURED: the id comes from a fuzzy match over the registry and the confidence
is a literal `"MEDIUM"` in `src/api_resolve.py`.

**What happens when it is wrong?** The four flags, again. It is built to flag
uncertainty rather than hide it, and section 3b is what that looks like.

**How do you know it works?** A frozen regression suite of 200 labelled rows,
currently **200/200**, plus **816 tests**, both enforced by a pre-push gate
that blocks a regression from landing. Every change is recorded per row rather
than by headline total — **96 scoreboard entries** so far.

[If asked why the suite is 200 rows rather than 201: the registry was refreshed
from DC's September export on 2026-09-16 and three rows stopped passing. Two were
cases built to check that the tool *refuses* to choose between two confusable
businesses at one address — and in September one of those businesses lost its
licence and the other moved, so there was nothing left to be confused by. Rather
than edit them to green, which turns a guardrail into a test that passes no matter
what, they were re-pointed at two pairs of confusable businesses still trading at
one address today, each verified by deleting the competitor and confirming the
tool becomes confident again. Both pass. The third, `C028`, was retired: it had
been testing a principle it never actually exercised. What it exposed on the way
out is recorded and is worth saying if pressed — when a complaint names a street
with no house number, a distinctive name still resolves correctly, but a
near-generic one can reach MEDIUM on a 92-business corridor, and nothing yet
checks for that combination. It is written up as a known gap rather than carried
as a test that was passing for the wrong reason.
`docs/tasks/TASK_11_registry_adoption.md` §6.]

**How much time does it save?** Not measured. See section 4. Do not quote a
number.

**Who is accountable when it is wrong?** The reviewer, by design — the tool
proposes and a person disposes. Every decision is recorded with the reviewer's
selection, so the audit trail is a real one.

### The Head of IT

**Where does our data go?** Nowhere, as you will see it today. The app runs on
this host and the browser reaches it over localhost. Both external fallbacks
are opt-in CLI flags and the reviewer app calls neither. Streamlit's own usage
reporting is off in the file rather than assumed off: `.streamlit/config.toml`
sets `gatherUsageStats = false`, and a test fails if that file and the
documentation ever stop agreeing. Hand over `docs/IT_DATA_FLOW.md` — one page,
in/out/stored/contacted.

**What if we never pass that flag?** Then nothing external is contacted and no
API key is needed. Both fallbacks are off by default.

**What does it depend on?** Six packages: `rapidfuzz`, `usaddress`, `pandas`,
`pytest`, `streamlit`, `requests`. Python 3.10 or newer — say it that way, not
as a packaging constraint, because there is no `pyproject.toml` or `setup.py`
and nothing enforces it. No machine-learning stack in the default install.

**Can it touch our case records?** No. It reads a spreadsheet and returns a
copy with columns added.

**Where does the reference list come from?** Public DC government downloads —
DLCP Basic Business Licences for the 19,053-row storefront registry, and DLCP
plus the DHCD Rent Registry for the residential lane. Local snapshots, not live
queries.

**Why does the shipped registry have 19,053 rows?** Have the funnel rather
than a hand-wave. MEASURED 2026-09-17 against the September export: 278,616
raw → 75,963 active → 70,429 also `Business License` → 33,414 in the
storefront lane once `BUSINESSACTIVITY` removes 37,007 housing rows and
quarantines 8 blank ones → 33,285 with a usable name → 21,780 with a DC
premise address → 18,148 unique name-plus-premise → 17,085 after skipping
near-duplicates of an existing DSLBD row, plus 1,968 DSLBD rows = **19,053**.
Two drops carry the weight and neither is a loss: **11,089** premises are
outside DC — a DC licence does not mean a DC storefront — and **3,632** are
renewals or several licences at one store. Only **416** rows are lost to
unreadable source data (298 zips that don't parse, 116 addresses with too few
comma-separated parts, 2 placeholder cities). The rebuilt registry this funnel
describes is byte-identical to the shipped file (sha256 `2b6250e0ced28159…`,
matching `EVAL.md` row 93).

**Who maintains it after the contract ends?** A fair question and an open one,
so do not bluff it. The handover surface is real: a governance file, a code
map, 816 tests, and a pre-push gate that blocks a regression. The owner and the
hosting decision are theirs to make, and `docs/IT_DATA_FLOW.md` closes with the
list of what they need to decide — system owner, hosting, access, transport,
retention, backups, permitted outbound services.

---

## 7. The numbers you may say, and the ones you may not

Every figure below is bound to an artefact that fails the test suite if the
figure drifts. That is the point of the column.

| say | value | what enforces it |
|---|---|---|
| tests | **816** | `PYTEST_BASELINE` in `.githooks/pre-push` |
| Tier A | **200/200** | the four counted suites, 44 + 45 + 21 + 90; the frozen set moved from 201 to 200 rows on 2026-09-16 |
| scoreboard entries | **96** | `EVAL.md`'s highest row |
| September housing licences excluded by the revised builder | **37,007** of **70,429**, **52.5%** | re-derived from the September raw export; **adopted 2026-09-16**, this is the shipped figure |
| registry rows | **19,053** | counted in `dc_businesses.csv` (was 18,048 on the July snapshot; corrected 2026-09-16) |

**Do not say out loud:**

- **Any lead count.** They move when the sources are rebuilt. Say "many",
  "some", "none".
- **Any hours-saved or efficiency number.** It does not exist. See section 4.
- **Any figure not in the table above.** If you need one you do not have, say
  you will measure it and follow up — which costs nothing, where a wrong number
  in front of a COO costs the room.

---

## 8. What not to do live

- **Do not run "Review a batch"** against a file you have not pre-run. Single
  lookup writes nothing; batch review writes a decision file under `output/`.
- **Do not type an address that is not in section 3.** The index holds 25,302
  address keys and 24,857 quadrant-less forms that resolve to a quadrant
  prompt. An unrehearsed one probably lands on an empty state.
- **Do not open the offline capture on a shared screen** without checking what
  is on it first. It carries residents' names and unit numbers.

---

## The one thing to get right

If the hour goes badly and only one moment lands, make it section 3b. A tool
that returns nothing and tells you why is the claim this project actually
makes. Everything else — the flags, the funnel, the test count — is evidence
for that one sentence.
