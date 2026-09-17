# Fluency — the document to speak from

For the 17 September review, to the sponsor with the **COO** and the **Head of
IT** present. It follows the deck slide by slide. Read it beforehand; hold it
while you stand.

Three conventions. **Bold monospace** is what you type into the app. Quoted
blocks are the tool's own words — say them as written, or let the screen say
them. Bracketed notes are for you, never out loud.

Each slide below gives you two things: **Say** is the minimum that must leave
your mouth before you advance, and **If asked** holds the answers that belong
at that moment rather than at the end. Everything in **If asked** was verified
against the code or the data on 2026-09-17.

---

## The shape of the hour

Twenty minutes of slides, ten minutes live, then questions. Fifteen slides.

Two of the three people are seeing this cold, so slides 1 to 3 are catch-up and
you cannot skip them. The boss asked for two things beyond that: trace real
entries through every stage of the code, and say how this would reach
Salesforce. Slides 4 to 10 are the first. Slide 13 is the second.

Each guest arrives with one question. The COO asks what happens when it is
wrong and who is accountable. The Head of IT asks what it touches and who
maintains it. Both are answered by properties the script already has, so fold
the answers in as you go instead of saving a section for them.

**Before the room is watching.** Launch the app and spend one throwaway lookup.
The server needs 15–20 seconds from launch before it answers on 8501, and the
residential index builds on the first lookup rather than at boot, so the first
search of the day costs a further ten seconds. Neither delay is a fault, and
neither should happen on a shared screen.

If the app will not start, `output/demo_capture/demo_capture.html` holds eight
rows as they rendered on 2026-09-14 and opens from `file://` with no server. It
is a fallback, not a substitute — nothing in it recomputes, and the CVS refusal
is worth far more live. **Check what is on it before you share a screen.** It
carries residents' names beside their unit numbers, which is why it lives under
gitignored `output/`.

---

## 1 · Cover — *A Python script that turns typed complaints into business licence IDs*

**Say.** What the hour does, in one sentence: I will show you a problem in the
complaint data, walk real entries through the script one stage at a time, run it
in front of you, and ask for two things.

Then read the last line on the slide out loud. **You wrote it, it runs on your
machine, on public DC data, and nothing was bought.** That sets expectations
correctly and it happens to be true.

Do not open on the technology. Do not open on your CV.

**If asked, is this a product we are buying?** No. It is Python on a laptop,
reading public files. No vendor, no cloud service, no contract, no licence fee.

---

## 2 · Problem — *three different ways in*

**Say.** Complaints arrive as free text from three places — the public website,
staff typing during intake, hotline spreadsheets kept by hand. None of the three
records the business licence ID. So the same company reaches the caseload spelled
several ways.

Give both consequences, because they are the two payoffs the whole hour returns
to. Staff burn time working out who to contact. Any count of complaints against
a business is wrong, because it splits across spellings.

Do not mention the script yet.

**If asked, how many complaints does this affect?** Unknown, and say so flatly.
You have never seen a real complaint record. Measuring that is part of what you
are asking for at the end.

---

## 3 · What it does — *reads the entry, searches the registry, proposes a business*

**Say.** The script in one screen. A reviewer typed "starbucks on P street" at
1429 P St NW; the script proposed STARBUCKS COFFEE at that address, HIGH
confidence. That same entry runs live later, so they see it twice.

Name the two sources out loud. DC's Basic Business Licence export gives
**19,053** storefronts. DHCD's Rent Registry gives **26,262** rental properties.
Both are public open data. Neither is a complaint record.

Read all three lines of the dark card. It never overwrites what someone typed,
it never asserts a match it cannot evidence, it never decides anything a person
cannot reverse. Those three sentences buy you the rest of the hour with a COO in
the room.

Then: **it proposes, a person disposes.** Say it again at slide 7. The repetition
is deliberate.

**If asked, can it touch our case records?** No. It reads a spreadsheet and
returns a copy with columns added. Every original column travels through
untouched.

**If asked, can it invent a business that does not exist?** No. Every
`entity_id` comes from the registry. Even the optional external lookup cannot
mint one — a Foursquare hit becomes an id only if it independently re-matches a
real registry row, and that path is capped at MEDIUM and can never reach HIGH.

---

## 4 · Six stages — *the spine of the code walk-through*

Two minutes. The traces that follow are where it lands.

**Say the fuzzy ratio first**, using the box at the top, because every number
below it is one. It compares two pieces of text and returns the percentage of
characters they share. Identical text scores 100. "WALLGREENS" against
"WALGREENS" scores **94.7** — one missing letter. "NEST DC LLC" against "NEST
DC, LLC" scores **95.7** — one comma. Once they hold that, the table reads
itself.

**Then read stage 4 out loud with its numbers.** 92% to assert, 80% to suggest,
and if the best two candidates land within 3 points it refuses to separate them
and hands the row to a person. That one rule is most of the script's honesty.

**Then make cap versus refuse land**, because the next two slides are one of
each. Cap: I have an answer, I am less sure than usual. Refuse: I have no
answer, here is what I saw.

**If asked about the 15** [the one the Head of IT tends to pull]: it counts how
many *different registered names* use a word, not how many storefronts a chain
runs. STARBUCKS is used by 5 names, CVS by 4, SAFEWAY by 3. Common vocabulary
sits far higher — COFFEE 58, MANAGEMENT 201, LLC 4,591. Brand words land between
2 and 7, ordinary words start in the hundreds, and 15 sits in the empty gap. The
floor was re-derived on this month's registry refresh and kept where it was, not
raised.

**If asked why 92 and 80:** both were tuned against the 200-case regression set.
Moving either is a measured change with a recorded result, not a preference.

**If asked whether it is machine learning:** no. It is string comparison against
thresholds, and every decision it makes can be read off the screen. Nothing is
trained and nothing is a black box.

**If asked what stage 5 can do:** confirm or withhold, never choose. An address
cannot select a business on its own, because a bare street holds dozens of
unrelated ones.

---

## 5 · Trace one — *Starbucks, loosely described*

Ninety seconds, one table row at a time. Do not rush it. This is the slide the
email asked for.

**Say at stage 2**, pointing at the number 5: STARBUCKS is distinctive not
because the chain is small, but because only five registered names use the word.
That is what the threshold on the last slide counts. The search drops from
19,053 rows to 43.

**Say at stage 4**, and pause here: the name matched perfectly, and that still
was not enough, because 43 rows carry it. The name narrows. The address decides.

**Say at the bottom panel.** Both rejected candidates score 90% on the name.
A tool that scored names alone had a one-in-three chance here. The address turned
a coin flip into a decision — and the reviewer sees the rejects, so the decision
stays checkable.

**If asked whether it handles "14th and P" or "between P and Q":** not yet. It
reads the street and discards the cross street, so it would fall back to the
street alone. It is written up and it is a small fix. Do not volunteer this.

---

## 6 · Trace two — *the one that refuses*

The most important slide in the deck, and it costs sixty seconds.

**Say why it is different.** Every AI demonstration these two have sat through
traced a success. This one traces a refusal, down to the stage that declined and
the exact reason.

**Read the middle panel out, line by line.** Identical brand. Identical house
number. Identical street. Identical ZIP, 20017. The only difference is NE
against NW, and the complaint never carried a quadrant. No clever algorithm
recovers a word nobody typed. So the script returns nothing, names both
candidates, and asks.

**Then the sentence underneath:** a script that guessed here would be right half
the time, and nobody would ever learn which half.

**Then the recommendation, slowly, to the COO.** Add "NE" and the same entry
resolves to HIGH immediately. So make the quadrant a required field at intake.
One field removes this whole class of failure, it costs nothing, and it falls
straight out of a code trace.

Tell them they will see this live in a few minutes.

**If asked how two stores share a number** [likely from IT]: DC's own licence
registry carries CVS#1333 twice, under two quadrants, under two different
licence categories. So the defect sits in the source data as well as in the
complaint. Both are real.

---

## 7 · Flags — *how it decides, and how it declines*

The COO's slide. Do not linger; the traces already demonstrated it.

**Say.** Four flags. HIGH is safe to accept in bulk, MEDIUM gets a quick glance,
REVIEW means two candidates too close to separate, NO_MATCH means it will stand
behind nothing. Two of the four exist only so the tool can decline.

**Then the sentence on the card:** the design bias is toward admitting "no
match" over asserting a wrong one.

**If asked who is accountable when it is wrong:** the reviewer, by design. The
tool proposes, a person disposes, and every decision is recorded against the
reviewer who made it. So the audit trail is a real one.

**If asked how you know it works:** a frozen set of 200 labelled cases, passing
**200/200**, plus **816** automated tests, both enforced by a gate that blocks a
regression from landing. Every change is recorded per row rather than by
headline — 96 scoreboard entries so far, including the ones that made things
worse.

---

## 8 · Residential — *the same defect, in housing*

The centre of the meeting. Slow down.

**Name the defect first**, using the dark box, because they will recognise it
from slide 2. DC's rental registry stores the manager's name as free text,
exactly as a complaint form does. Nobody types it the same way twice, so one
company files under many names and the registry counts each as separate.

**Then the number that matters to a lawyer: 239 companies are currently counted
as 635.** That is the reason a pattern against a large manager never assembles.

**Then the point to land hardest.** You built nothing new. You pointed the
storefront name function at the housing file and ran it. It worked on the first
run. That is the cheapest evidence available that the approach transfers.

**If asked how confident you are in those merges** — go straight to it, do not
wait for the limits slide: they are unaudited. The storefront equivalent is
measured at **0.47%** wrong merges against labelled data. No labels exist for
housing yet, and building them is part of what you are asking for.

**If asked why the storefront registry excludes housing at all:** deliberately,
and it is measured. The builder excludes **37,007** housing licences of
**70,429** active business licences, **52.5%**. Including them was tried on
2026-07-28, degraded matching broadly, and was reverted the same day. The
residential lane exists because of that exclusion, and it is lead-only for the
same reason.

---

## 9 · Spellings — *one company, eight ways*

**Let them read the NEST DC row** before you say anything. Six spellings, one
with a trailing comma, one with a trailing period. That is not carelessness by
filers. It is what free-text entry always produces. THOS D WALSH is the row
people remember: eight ways to write one name.

**Then make the brand mechanism explicit**, because it answers the question
forming in the room. The script deletes and rewrites nothing. It picks one brand
as the heading and files every spelling underneath it, so you can always ask what
a brand absorbed and get the list back. Auditability is the point, not tidiness.

**Then tie it back.** Both traces opened with the words "exact brand". This table
is what that phrase looks up. They have now seen the same machinery twice, once
on storefronts and once on housing.

**Close on the last line.** Uniform names are not neatness. They are the
precondition for seeing a pattern at all.

---

## 10 · Traces three and four — *a tenant who cannot name the company*

**Set the input up honestly.** A tenant files a complaint and does not know who
owns the building. They write something like "my landlord" and give the address.
The name field is worthless, so the address carries the whole lookup. In housing
that is the common case, not the edge case.

**Walk the three steps in order, without paraphrasing.** The address becomes a
property key. The key is looked up across 26,262 properties and 77,683 recorded
relationships. Every party on record comes back — owner, manager, licensee,
agent. Then the last line: a 400-unit portfolio and a single rowhouse take
exactly the same three steps. Size changes nothing.

**Point at the spacing.** "Atlantic Residential C  LLC" carries a double space;
"Novo   Management" carries three. That is raw public data, untouched. It is why
name uniformity is the whole job. For the Head of IT, dwell on CT Corporation
System and CT CORPORATION — one registered agent, filed twice, inside one
building's record.

**Say the bottom line every single time this screen is up.** These are leads,
not findings. They are what the housing records say about the property. Not proof
of ownership, not a claim about who is responsible, not a resolution. No lawyer
is in the room, so you hold that line.

**If asked which lead is the responsible party:** the lane does not rank them and
cannot. Ranking is a research problem that would need 50 to 100
attorney-adjudicated cases, which do not exist. Lead-only is a design decision,
not an omission.

**If asked why these two addresses:** both return companies only. Most addresses
return natural persons beside their unit numbers, and those do not belong on a
shared screen. [Emergency backups `2125 14th St NW` and `1000 New Jersey Ave SE`
both return residents' names. Say what is on screen if you are forced to use one.]

---

## 11 · Ownership gap — *Greystar appears exactly once*

Frame this as the next build, not as a confession. Do not skip it — if the Head
of IT works the gap out alone, everything else gets discounted.

**Say the logic in one breath.** Greystar files each property under its own LLC
and partner manager names. Every one of those names is spelled correctly. So a
spelling tool finds nothing. The gap is real, and it is a different gap from the
one you solved.

**Then the empty column, which is the strongest thing on the slide.** The schema
anticipated the question and left the answer blank on all 81,195 rows rather than
guessing from a shared address or a shared registered agent — which, as the last
trace showed, would have been easy and wrong. For the COO, that restraint is the
compliance story.

**Then spend your time on the three routes**, because that is what is new.
Recorder of Deeds says who bought it. Property tax records say who pays.
Beneficial-owner filings say who controls it. Each is a document a court already
accepts. You are not proposing to infer ownership from patterns; you are
proposing to read it off records that state it.

**If asked what it would cost:** it depends which of the three OAG can already
access, and you would scope it once the schema questions are answered. That is a
real answer, not a dodge.

---

## 12 · Demo — *the same four entries, running*

**Type only these four, in this order.** All verified live 2026-09-17.

1. **`starbucks on P street`** / **`1429 P St NW`** → STARBUCKS COFFEE, HIGH.
   Say: the filler words did not matter, and 42 other Starbucks rows lost on the
   address. Point at the rejected candidates.
2. **`CVS`** / **`3601 12th St`** → REVIEW, two candidates, both CVS#1333, NW and
   NE. **Stop and let it sit.** Then type it again as **`3601 12th St NE`** and
   it returns HIGH. That before-and-after is the best thirty seconds of the demo.
3. **`my landlord`** / **`945 Florida Ave NW`** → six leads, every one a company.
   Point at the three Atlantic Residential spellings. JBG Smith is the manager.
4. **`my landlord`** / **`310 Hamilton St NW`** → six leads, a single building,
   CT Corporation twice under two spellings. Same method, much smaller landlord.

**Then open it up.** Ask them to name a DC business and give a street address.
Keep it to plain entries. Do not invite stress-testing of phrasing, and do not
take a cross-street description.

**If an audience entry returns nothing, or REVIEW, that is a good outcome.** Say
why it declined, out loud, reading the evidence line on screen. You have spent
the whole deck arguing that refusing is the feature. Let it demonstrate itself.

[Safe seed if the room goes quiet: **`Safeway`** / **`1701 Corcoran St NW`**
returns HIGH.]

[Say "many leads" rather than a count on any residential screen. Lead counts move
when the sources are rebuilt, and a number said out loud is a number that can be
wrong in front of the room.]

**Two things not to do.** Do not run "Review a batch" — it writes a decision file
under `output/`. Do not type an unrehearsed address; the index holds 25,302
address keys and an improvised one probably lands on an empty state.

**If someone's own address fails:** likely a unit welded to the quadrant, like
`SE304`. That form fails almost always. Say so plainly and move on.

---

## 13 · Salesforce — *two jobs, not equally hard*

The second thing the email asked for. The Head of CTR thinks the backlog is the
easier half; he is right, and this slide says so.

**Say why the backlog is easier in mechanism terms, not optimism.** A file in, a
file out. No live org to write to, no response-time budget, nothing in anyone's
way, and a bad run is simply re-run. None of that holds for live intake.

**Name the APIs**, because the Head of IT wants to hear that you know them.
Out: a **Bulk API 2.0 query job**, which returns CSV and runs asynchronously, so
nothing times out. Back in: a **REST upsert keyed on an external ID**, so running
it twice cannot create duplicates.

**Then immediately add the third option**, because it lowers the cost of saying
yes: a manual CSV export from a sandbox needs no API access whatsoever. That is
enough to start.

**Say what you are deliberately not proposing.** No Apex rewrite. No
auto-creating thousands of Account records in their org. No reading narratives or
attachments.

**If asked where our data goes:** nowhere, as you are seeing it today. The app
runs on this host and the browser reaches it over localhost. Both external
lookups are opt-in command-line flags, and the reviewer app calls neither.
Streamlit's own usage reporting is off in the config file, and a test fails if
the file and the documentation ever disagree. Hand over `docs/IT_DATA_FLOW.md` —
one page, in, out, stored, contacted.

**If asked about hosting:** today the browser reaches it over localhost, so no
complaint text crosses a network. Host it on a shared server and
browser-to-host traffic becomes a real boundary. That is IT's decision, and the
honest framing is that your page describes application code, not a packet
capture.

**If asked what it depends on:** six packages — `rapidfuzz`, `usaddress`,
`pandas`, `pytest`, `streamlit`, `requests` — and Python 3.10 or newer. No
machine-learning stack.

**If asked who maintains it after the contract ends:** a fair question and an
open one, so do not bluff. The handover surface is real — a governance file, a
code map, 816 tests, and a gate that blocks a regression. The owner and the
hosting decision are theirs, and `docs/IT_DATA_FLOW.md` closes with the list of
what they need to decide: system owner, hosting, access, transport, retention,
backups, permitted outbound services.

---

## 14 · Limits — *four rows, named before anyone finds them*

A limit you name is rigour. The same limit found by IT halfway through is a
retraction.

**Lead with the closed-business row**, because it is the best story on the slide.
You did not guess, you measured, and the obvious fix lost. **Then give your own
fix out loud:** search active licences first, and fall back to expired ones only
when nothing matches. That keeps today's accuracy and still reaches closed
businesses. Do not promise a date.

**Row two:** a business licensed next month cannot match a complaint filed today,
so the backlog needs re-running periodically. The two halves need each other.

**Row three will generate discussion, so leave room.** A live system that flags
REVIEW creates a queue, and a queue with no owner quietly becomes a backlog. The
script never picks a candidate to keep the queue moving, and it records which
reviewer decided. Staffing it is a management call, not a technical one — **and
if they ask who should own it, that is their decision, not your proposal.**

**Read the dark row in a different tone,** because it is not a failure. Tenant
complaints staying in REVIEW is intended. And matching runs only after a
complaint is saved, so a slow lookup can never stop somebody filing — that
sentence removes the risk objection before it forms.

**Read the grey strip once, quickly, and move on.** It is evidence of discipline,
not the argument. The card worth a beat is 96 measurements including the ones
that made things worse, because that is why the other numbers can be trusted.

**Not on a slide any more, so say it if it comes up:** the script has never run
on a real complaint, every evaluation set is synthetic, and the housing merges
are unaudited.

**If pushed on the expired-licence numbers** [measured 2026-09-17]: expanding to
expired licences adds 19,882 net-new businesses, and accuracy falls
monotonically — 200/200 today, 197 at a 12-month window, 196 at 24 months, 184
with everything. Zero improvements at any size. Two measured causes: common words
stop being distinctive once the registry doubles, with 391 words crossing the
threshold, PLUMBING and HARDWARE and TAX and DEPOT among them; and one-off
licences displace real storefronts, because 16.3% of expired records are not
storefronts at all. One regression came from a real complaint being displaced by
SAFEWAY GRAND RE-OPENING CEREMONY.

**If asked how much time it saves — the one number a COO most wants — do not
give one.** It is not measured. An unmeasured efficiency claim is the most
expensive mistake available in this room. Say you will measure it and follow up.

---

## 15 · Close — *and the two asks*

**Three sentences, three payoffs, ascending. Say them slowly and add no fourth.**

One: the licence ID carries the registered agent with it, so staff stop hunting
for who to call. Small per complaint, large across thousands. Two: structure
makes the counts real — the argument you opened with, closed. Three lands
hardest, so slow down for it. Enforcement runs on counts. A pattern of complaints
against a large residential company is the evidence that supports action, and
today that pattern never assembles, because one company is filed under eight
names. Fixing the spelling is not clerical work. It is what makes the pattern
visible.

### Then make the two asks out loud

**They are not on a slide. They happen only if you say them.**

**Ask one, to the sponsor.** Let me run this on real complaints once. Old
complaints, not live ones. Only the business name and address fields — no
consumer details, no narratives, no attachments. A sandbox or a de-identified
export is fine. This is the half that fixes the counts, and it is the easier
half.

**Ask two, to the Head of IT.** Tell me how complaints are stored. Which records
hold a complaint, which fields hold the business, and what marks one as a tenant
case. Seven questions in total, and you will send them in writing. Screenshots of
their setup would answer them; you need no complaint contents.

**Then say plainly that neither one needs a decision in this room.** Each needs a
name and a date.

[Later, not today, and only if there is time: scoping the ownership work — turning
property LLCs into the companies behind them, the Greystar question answered
properly.]

### The seven questions, to ask directly or send afterwards

1. Which object stores a submitted complaint?
2. Where are respondent businesses stored, and how many per complaint?
3. What are the field API names and types for the business fields?
4. Can one complaint name several businesses?
5. Which field marks a complaint as tenant rather than consumer?
6. What is the current staff correction and approval workflow?
7. Which object, if any, is OAG's canonical business record?

Question 5 matters most for the residential work — the router needs the real
stored values, not guessed wording. Question 7 prevents the worst outcome,
auto-creating thousands of Account records in their org; frame it that way and IT
will engage. Useful artefacts if he offers: an object relationship diagram, a
field list with API names, picklist values.

**Then take questions.** Anything you cannot answer, say you will measure it and
follow up rather than estimate. Say that out loud at least once.

**Sent afterwards:** a one-page data flow for IT, a one-page summary for the COO,
and the full discovery question list.

---

## The numbers you may say, and the ones you may not

Every figure below is bound to an artefact that fails the test suite if the
figure drifts.

| say | value | what enforces it |
|---|---|---|
| tests | **816** | `PYTEST_BASELINE` in `.githooks/pre-push` |
| frozen cases | **200/200** | four counted suites, 44 + 45 + 21 + 90 |
| scoreboard entries | **96** | `EVAL.md`'s highest row |
| storefront registry rows | **19,053** | counted in `dc_businesses.csv`, September export |
| rental properties | **26,262** | DHCD Rent Registry, 2026-09-01 export |
| recorded relationships | **77,683** | the residential index |
| manager names merged | **2,535 → 2,139** | 239 companies counted as 635 |
| wrong merges, storefronts | **0.47%** | against labelled data |

One more, kept in the column shape the test suite checks:

| measurement | housing licences | active business licences | share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Read it aloud as "37,007 housing licences excluded of 70,429 active, 52.5%".

**Do not say out loud:**

- **Any lead count.** They move when the sources are rebuilt. Say "many", "some",
  "none".
- **Any hours-saved or efficiency number.** It does not exist.
- **Any figure not in the table above.** If you need one you do not have, say you
  will measure it and follow up. That costs nothing. A wrong number in front of a
  COO costs the room.

---

## The one thing to get right

If the hour goes badly and only one moment lands, make it slide 6 — the CVS
refusal, and the required-quadrant recommendation that falls out of it. A script
that returns nothing, tells you exactly why, and hands you a fix is the claim
this project actually makes. Everything else is evidence for that one sentence.
