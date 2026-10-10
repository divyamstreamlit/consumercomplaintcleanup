# Fluency — the document to speak from

This is for the 17 September review, with the COO and the Head of IT in the
room alongside the sponsor. It follows the deck slide by slide. Read it
beforehand, and hold it while you stand.

Two conventions, and only two. Anything in `monospace` is what you type into
the app. Anything in [square brackets] is for you and never leaves your mouth.

The hour runs twenty minutes of slides, ten minutes live, then questions,
across fifteen slides. Two of the three people are seeing this cold, so the
first three slides are catch-up and you cannot skip them. Your boss asked for
two things beyond that: trace real entries through every stage of the code, and
say how this would reach Salesforce. Slides four to ten are the first. Slide
thirteen is the second.

Each guest arrives with one question. The COO wants to know what happens when
the tool is wrong and who is accountable for it. The Head of IT wants to know
what it touches and who maintains it. Both questions are answered by properties
the script already has, so fold the answers in as you go rather than saving a
section for them at the end.

Before the room is watching, launch the app and spend one throwaway lookup. The
server needs fifteen to twenty seconds before it answers, and the residential
index builds on the first lookup rather than at boot, so the first search of
the day costs another ten seconds. Neither delay is a fault. Neither should
happen on a shared screen. If the app will not start at all,
`output/demo_capture/demo_capture.html` holds eight rows as they rendered on
2026-09-14 and opens with no server. Check what is on it before you share a
screen, though — it carries residents' names beside their unit numbers.

---

## 1. Cover

Say what the hour does in one sentence. You will show them a problem in the
complaint data, walk real entries through the script one stage at a time, run
it in front of them, and ask for two things.

Then read the last line on the slide out loud. You wrote this, it runs on your
machine, it reads public DC data, and nothing was bought. That sets
expectations correctly and it happens to be true. If anyone asks whether this
is a product the office is buying, the answer is no — it is Python on a laptop
reading public files, with no vendor, no cloud service, no contract and no
licence fee.

Do not open on the technology, and do not open on your CV.

## 2. The problem

Complaints arrive as free text from three places: the public website, staff
typing during intake, and hotline spreadsheets kept by hand. None of the three
records the business licence ID. So the same company reaches the caseload
spelled several ways, and nobody can tell that the spellings are one company.

Give both consequences, because the whole hour returns to them. Staff burn time
working out who to contact. And any count of complaints against a business is
wrong, because the count splits across spellings.

Do not mention the script yet. If someone asks how many complaints this
affects, say plainly that you do not know. You have never seen a real complaint
record, and measuring that is part of what you will ask for at the end.

## 3. What the script does

This is the whole script in one screen. A reviewer typed "starbucks on P
street" at 1429 P St NW, and the script proposed STARBUCKS COFFEE at that
address with HIGH confidence. That same entry runs live later, so they see it
twice.

Name the two sources out loud. DC's Basic Business Licence export gives 19,053
storefronts, and DHCD's Rent Registry gives 26,262 rental properties. Both are
public open data, and neither is a complaint record.

Read all three lines of the dark card rather than summarising them. The script
never overwrites what someone typed, it never asserts a match it cannot
evidence, and it never decides anything a person cannot reverse. Those three
sentences buy you the rest of the hour with a COO in the room. Then say that it
proposes and a person disposes, and say it again at slide seven. The repetition
is deliberate.

Two questions tend to land here. Can it touch our case records? No — it reads a
spreadsheet and returns a copy with columns added, and every original column
travels through untouched. Can it invent a business that does not exist? Also
no. Every entity ID comes from the registry, and even the optional external
lookup cannot mint one, because a Foursquare hit becomes an ID only if it
independently re-matches a real registry row, and that path caps at MEDIUM.

## 4. The six stages

This is the spine of the code walk-through, and it should take two minutes. The
traces that follow are where it lands.

Define the fuzzy ratio first, using the box at the top, because every number
below it is one. It compares two pieces of text and returns the percentage of
characters they share, and identical text scores 100. "WALLGREENS" against
"WALGREENS" scores 94.7, losing a single letter. "NEST DC LLC" against "NEST
DC, LLC" scores 95.7, losing a comma. Once the room holds that, the table reads
itself.

Then read stage four out loud with its numbers. The script needs 92 to assert a
match and 80 to suggest one, and if the best two candidates land within three
points it refuses to separate them and hands the row to a person. That one rule
is most of the script's honesty.

Then make the difference between capping and refusing land, because the next
two slides are one of each. Capping means the script has an answer and is less
sure than usual. Refusing means it has no answer, and says what it saw instead.

The Head of IT tends to pull on the number 15, so have the answer ready. It
counts how many different registered names use a word, not how many storefronts
a chain runs. Five registered names use STARBUCKS, four use CVS, three use
SAFEWAY. Ordinary vocabulary sits far higher — 58 names use COFFEE, 201 use
MANAGEMENT, 4,591 use LLC. Brand words land between two and seven, common words
start in the hundreds, and 15 sits in the empty gap between them. That floor was
re-derived on this month's registry refresh and kept where it was rather than
raised.

If anyone asks why 92 and 80, both were tuned against the 200-case regression
set, and moving either is a measured change with a recorded result rather than
a preference. If anyone asks whether this is machine learning, it is not — it
compares strings against thresholds, nothing is trained, and every decision it
makes can be read off the screen. And if anyone asks what stage five can do, it
can confirm a candidate or withhold confidence from one, but it can never
choose, because a bare street holds dozens of unrelated businesses.

## 5. Trace one, the Starbucks

Walk this one table row at a time and give it ninety seconds. Do not rush it —
this is the slide the email asked for.

At stage two, point at the number five. STARBUCKS is distinctive not because
the chain is small but because only five registered names use the word, and
that is what the threshold on the last slide counts. The search drops from
19,053 rows to 43.

Pause at stage four. The name matched perfectly and that still was not enough,
because 43 rows carry it. The name narrows the field, and the address decides.

The two rejected candidates at the bottom matter more than they look. Both
score 90 on the name. A tool that scored names alone had a one-in-three chance
here, and the address is what turned a coin flip into a decision. The reviewer
sees both rejects, so the decision stays checkable afterwards.

[Do not volunteer this, but answer it honestly if asked. A cross-street phrase
like "between P and Q" is discarded rather than used, so the script falls back
to the street alone. It is written up and it is a small fix.]

## 6. Trace two, the refusal

This is the most important slide in the deck and it costs sixty seconds.

Say why it is different from every AI demonstration these two have sat through.
Those traced a success. This one traces a refusal, down to the stage that
declined and the exact reason it declined.

Read the middle panel out line by line. The brand is identical, the house
number is identical, the street is identical, and the ZIP is identical at
20017. The only difference is NE against NW, and the complaint never carried a
quadrant. No clever algorithm recovers a word that nobody typed. So the script
returns nothing, names both candidates, and asks.

Then the sentence underneath it: a script that guessed here would be right half
the time, and nobody would ever learn which half.

Then give the COO the recommendation, slowly. Add "NE" and the same entry
resolves to HIGH immediately, so make the quadrant a required field at intake.
One field removes this entire class of failure, it costs nothing, and it falls
straight out of a code trace.

Tell them they will see this run live in a few minutes.

[If the Head of IT asks how two stores share a number: DC's own licence
registry carries CVS#1333 twice, under two quadrants and two different licence
categories. The defect sits in the source data as well as in the complaint.]

## 7. The four flags

This is the COO's slide, and you should not linger on it, because the traces
have already demonstrated what the table claims.

Four flags. HIGH is safe to accept in bulk, MEDIUM earns a quick glance, REVIEW
means two candidates too close to separate, and NO_MATCH means the script will
stand behind nothing. Two of the four exist only so the tool can decline. Then
read the card: the design bias runs toward admitting no match over asserting a
wrong one.

Two answers belong here. Who is accountable when it is wrong? The reviewer, by
design — the tool proposes, a person disposes, and every decision is recorded
against the reviewer who made it, so the audit trail is a real one. And how do
you know it works? A frozen set of labelled cases, each target in
`eval/targets.json` met, plus the test suite, both enforced by a gate that
blocks a regression from landing. Every change is recorded per row rather than
by headline; the scoreboard in `EVAL.md` holds those rows.

## 8. Housing carries the same defect

This is the centre of the meeting, so slow down.

Name the defect first, using the dark box, because the room will recognise it
from slide two. DC's rental registry stores the manager's name as free text
exactly as a complaint form does. Nobody types it the same way twice, so one
company files under many names and the registry counts each one as separate.

Then give the number that matters to an enforcement lawyer: 239 companies are
currently counted as 635. That is the reason a pattern against a large manager
never assembles.

Then land the point hardest. You built nothing new here. You pointed the
storefront name function at the housing file and ran it, and it worked on the
first run. That is the cheapest evidence available that the approach transfers.

Go to the caveat immediately if anyone asks how confident you are in those
merges, rather than waiting for the limits slide. They are unaudited. The
storefront equivalent is measured against labelled data, with the current
wrong-merge rate in the latest scoreboard row of `EVAL.md`. No labels exist for
housing yet, and building them is part of what you are asking for.

If anyone asks why the storefront registry excludes housing at all, the answer
is measured rather than assumed. The builder excludes 37,007 housing licences
out of 70,429 active business licences, which is 52.5%. Including them was
tried on 2026-07-28, degraded matching broadly, and was reverted the same day.
The residential lane exists because of that exclusion and is lead-only for the
same reason.

## 9. One company, eight spellings

Let them read the NEST DC row before you say anything at all. Six spellings,
one with a trailing comma, one with a trailing period. That is not carelessness
by filers — it is what free-text entry always produces. THOS D WALSH is the row
people remember, with eight ways to write one name.

Then make the brand mechanism explicit, because it answers the question forming
in the room. The script deletes nothing and rewrites nothing. It picks one
brand as the heading and files every spelling underneath it, so you can always
ask what a brand absorbed and get the list back. Auditability is the point
here, not tidiness.

Then tie it back. Both traces opened with the words "exact brand", and this
table is what that phrase looks up. The room has now seen the same machinery
twice, once on storefronts and once on housing.

Close on the last line. Uniform names are not neatness. They are the
precondition for seeing a pattern at all.

## 10. Traces three and four, the tenant

Set the input up honestly. A tenant files a complaint and does not know who
owns the building, so they write something like "my landlord" and give the
address. The name field is worthless, and the address carries the whole lookup.
In housing that is the common case rather than the edge case.

Walk the three steps in order without paraphrasing them. The address becomes a
property key, the key is looked up across 26,262 properties and 77,683 recorded
relationships, and every party on record comes back — owner, manager, licensee,
agent. Then say the last line: a 400-unit portfolio and a single rowhouse take
exactly the same three steps, and size changes nothing.

Point at the spacing in the names. "Atlantic Residential C  LLC" carries a
double space and "Novo   Management" carries three. That is raw public data,
untouched, and it is why name uniformity is the whole job. For the Head of IT,
dwell on CT Corporation System and CT CORPORATION — one registered agent, filed
two ways, inside a single building's record.

Say the bottom line every single time this screen is up. These are leads rather
than findings. They are what the housing records say about the property. They
are not proof of ownership, not a claim about who is responsible, and not a
resolution of the case. No lawyer is in the room, so you are the one holding
that line.

If anyone asks which lead is the responsible party, the lane does not rank them
and cannot. Ranking would need 50 to 100 attorney-adjudicated cases, which do
not exist, so lead-only is a design decision rather than an omission. And if
anyone asks why these two addresses, it is because both return companies only.
Most addresses return natural persons beside their unit numbers, and those do
not belong on a shared screen.

## 11. The ownership gap

Frame this as the next thing to build rather than a confession, and do not skip
it. If the Head of IT works the gap out alone, everything else gets discounted.

Walk the logic in one breath. Greystar files each property under its own LLC
and partner manager names, every one of those names is spelled correctly, and
so a spelling tool finds nothing. The gap is real, and it is a different gap
from the one you solved.

Then the empty column, which is the strongest thing on the slide. The schema
anticipated the question and left the answer blank on all 81,195 rows rather
than guessing from a shared address or a shared registered agent — which, as
the last trace showed, would have been easy and wrong. For the COO, that
restraint is the compliance story.

Then spend your time on the three routes, because that is what is new here. The
Recorder of Deeds says who bought the property. Property tax records say who
pays. Beneficial-owner filings say who controls it. Each one is a document a
court already accepts, so you are not proposing to infer ownership from
patterns — you are proposing to read it off records that state it.

If anyone asks what this would cost, say it depends which of the three OAG can
already access, and that you would scope it once the schema questions are
answered. That is a real answer rather than a dodge.

## 12. The live demonstration

Type these four entries in this order and nothing else. All four were verified
live on 2026-09-17.

Start with `starbucks on P street` at `1429 P St NW`, which returns STARBUCKS
COFFEE at HIGH. Say that the filler words did not matter and that 42 other
Starbucks rows lost on the address, then point at the rejected candidates.

Then `CVS` at `3601 12th St`, which returns REVIEW with two candidates, both
CVS#1333, one NW and one NE. Stop and let it sit. Then type it again as
`3601 12th St NE` and it returns HIGH. That before-and-after is the best thirty
seconds of the demo.

Then `my landlord` at `945 Florida Ave NW`, which returns six leads, every one
of them a company. Point at the three Atlantic Residential spellings, and note
that JBG Smith is the manager.

Then `my landlord` at `310 Hamilton St NW`, which returns six leads for a
single building rather than a portfolio, with CT Corporation appearing twice
under two spellings. Same method, much smaller landlord.

Then open it up and ask them to name a DC business and give a street address.
Keep it to plain entries. Do not invite stress-testing of phrasing, and do not
take a cross-street description.

If an audience entry returns nothing, or returns REVIEW, that is a good outcome
rather than a failure. Say why it declined, out loud, reading the evidence line
on screen. You have spent the whole deck arguing that refusing is the feature,
so let it demonstrate itself.

You also have something new to reach for. On a REVIEW or NO_MATCH row the
screen now offers a button reading "Search expired licences", which searches
19,882 closed or lapsed licences by name and by address. Nothing happens unless
you click it, and the lane caps at MEDIUM, because an expired licence shows
that a business once traded at an address rather than that it trades there now.
`gregorys coffee` at `443 7th St NW` is the entry to reach for if the room
gives you a business that has closed: the active lane returns NO_MATCH, and the
expired lane finds 443 7th Coffee and Bakery LLC by address. Say why the button
is a button. The script does not widen its own search — a reviewer does.

[That button also appears on the CVS entry, since CVS returns REVIEW. It is
inert unless clicked. Know it is there rather than discovering it live.]

[Safe seed if the room goes quiet: `Safeway` at `1701 Corcoran St NW` returns
HIGH.]

Say "many leads" rather than a count on any residential screen. Lead counts
move whenever the sources are rebuilt, and a number said out loud is a number
that can be wrong in front of the room.

Two things not to do. Do not run "Review a batch", because it writes a decision
file. And do not type an unrehearsed address, because the index holds 25,302
address keys and an improvised one probably lands on an empty state. If
somebody's own address fails, it is likely a unit welded to the quadrant, as in
`SE304`, which fails almost always. Say so plainly and move on.

## 13. Salesforce

This is the second thing the email asked for. The Head of CTR thinks the
backlog is the easier half, he is right, and the slide says so.

Say why the backlog is easier in terms of mechanism rather than optimism. A
file goes in and a file comes out. There is no live org to write to, no
response-time budget, nothing in anyone's way, and a bad run is simply re-run.
None of that holds for live intake.

Name the APIs, because the Head of IT wants to hear that you know them. Data
comes out through a Bulk API 2.0 query job, which returns CSV and runs
asynchronously, so nothing times out. Writes go back as a REST upsert keyed on
an external ID, so running it twice cannot create duplicates. Then add the
third option immediately, because it lowers the cost of saying yes: a manual
CSV export from a sandbox needs no API access whatsoever, and that is enough to
start.

Say what you are deliberately not proposing. No Apex rewrite, no auto-creating
thousands of Account records in their org, and no reading narratives or
attachments.

Several IT questions belong here. Where does our data go? Nowhere, as they are
seeing it today — the app runs on this host and the browser reaches it over
localhost, both external lookups are opt-in command-line flags that the
reviewer app never calls, and Streamlit's own usage reporting is off in the
config file, with a test that fails if the file and the documentation ever
disagree. Hand over `docs/IT_DATA_FLOW.md`, which covers in, out, stored and
contacted on one page. What about hosting? Today nothing crosses a network, but
host it on a shared server and browser-to-host traffic becomes a real boundary.
That is IT's decision, and the honest framing is that your page describes
application code rather than a packet capture. What does it depend on? Six
packages — rapidfuzz, usaddress, pandas, pytest, streamlit and requests — and
Python 3.10 or newer, with no machine-learning stack.

Who maintains it after the contract ends is a fair question and an open one, so
do not bluff it. The handover surface is real: a governance file, a code map,
a test suite, and a gate that blocks a regression. The owner and the hosting
decision are theirs to make, and `docs/IT_DATA_FLOW.md` closes with the list of
what they need to decide — system owner, hosting, access, transport, retention,
backups, and permitted outbound services.

## 14. The limits

A limit you name yourself reads as rigour. The same limit found by IT halfway
through reads as a retraction.

Lead with the closed-business row, because it is the best story on the slide.
You did not guess, you measured, and the obvious fix lost. Then give your own
fix out loud: search active licences first, and fall back to expired ones only
when nothing matches. That keeps today's accuracy and still reaches closed
businesses. Do not promise a date. [As of today the app does this, as a
reviewer-triggered button rather than an automatic fallback. Say so if the
subject comes up, but the slide is still honest as written, because the active
lane on its own searches active licences only.]

Row two says a business licensed next month cannot match a complaint filed
today, so the backlog needs re-running periodically and the two halves need
each other.

Row three will generate discussion, so leave room for it. A live system that
flags REVIEW creates a queue, and a queue with no owner quietly becomes a
backlog. The script never picks a candidate to keep the queue moving, and it
records which reviewer decided. Staffing that queue is a management call rather
than a technical one, and if they ask who should own it, that is their decision
to make rather than your proposal.

Read the dark row in a different tone, because it is not a failure. Tenant
complaints staying in REVIEW is intended. And matching runs only after a
complaint is saved, so a slow lookup can never stop somebody filing — that
sentence removes the risk objection before it forms.

Read the grey strip once, quickly, and move on. It is evidence of discipline
rather than the argument itself. The one card worth a beat is the 98 recorded
measurements including the ones that made things worse, because that is why the
other numbers can be trusted.

Two things are no longer on a slide, so say them only if they come up. The
script has never run on a real complaint and every evaluation set is synthetic.
And the housing merges are unaudited.

If anyone pushes on the expired-licence numbers, they were measured on
2026-09-17. Expanding to expired licences adds 19,882 net-new businesses, and
accuracy falls monotonically — 200 out of 200 today, 197 at a twelve-month
window, 196 at twenty-four months, and 184 with everything. Nothing improves at
any size. Two causes were measured. Common words stop being distinctive once
the registry doubles, with 391 words crossing the threshold, PLUMBING and
HARDWARE and TAX and DEPOT among them. And one-off licences displace real
storefronts, because 16.3% of expired records are not storefronts at all. One
regression came from a real complaint being displaced by SAFEWAY GRAND
RE-OPENING CEREMONY.

Do not give a number for time saved, which is the one figure a COO most wants.
It is not measured, and an unmeasured efficiency claim is the most expensive
mistake available in this room. Say you will measure it and follow up.

## 15. The close, and the two asks

Three sentences, three payoffs, ascending. Say them slowly and add no fourth.

First, the licence ID carries the registered agent with it, so staff stop
hunting for who to call — small per complaint, large across thousands. Second,
structure makes the counts real, which closes the argument you opened with.
Third lands hardest, so slow down for it. Enforcement runs on counts. A pattern
of complaints against a large residential company is the evidence that supports
action, and today that pattern never assembles, because one company is filed
under eight names. Fixing the spelling is not clerical work. It is what makes
the pattern visible.

**Then make the two asks out loud. They are not on a slide, so they happen only
if you say them.**

The first ask goes to the sponsor. Let me run this on real complaints once. Old
complaints rather than live ones, and only the business name and address fields
— no consumer details, no narratives, no attachments. A sandbox or a
de-identified export is fine. This is the half that fixes the counts, and it is
the easier half.

The second ask goes to the Head of IT. Tell me how complaints are stored: which
records hold a complaint, which fields hold the business, and what marks one as
a tenant case. There are seven questions in total and you will send them in
writing. Screenshots of their setup would answer them, and you need no
complaint contents.

Then say plainly that neither ask needs a decision in this room. Each one needs
a name and a date.

[Later, and only if there is time: scoping the ownership work, which turns
property LLCs into the companies behind them and answers the Greystar question
properly.]

The seven questions, to ask directly or send afterwards. Which object stores a
submitted complaint? Where are respondent businesses stored, and how many per
complaint? What are the field API names and types for the business fields? Can
one complaint name several businesses? Which field marks a complaint as tenant
rather than consumer? What is the current staff correction and approval
workflow? And which object, if any, is OAG's canonical business record?

The fifth question matters most for the residential work, because the router
needs the real stored values rather than guessed wording. The seventh prevents
the worst outcome, which is auto-creating thousands of Account records in their
org — frame it that way and IT will engage. If he offers artefacts, the useful
ones are an object relationship diagram, a field list with API names, and
picklist values.

Then take questions. Anything you cannot answer, say you will measure it and
follow up rather than estimate, and say that out loud at least once. Afterwards
you send three things: a one-page data flow for IT, a one-page summary for the
COO, and the full discovery question list.

---

## The numbers you may say, and the ones you may not

Every figure here names the artefact it comes from; quote that, not this
table, when a number has moved.

| say | value | what enforces it |
|---|---|---|
| tests | see `pytest_floor` | `eval/targets.json` |
| frozen cases | **200/200** | four counted suites, 44 + 45 + 21 + 90; `C304` decided 2026-09-24 (EVAL row 100) |
| scoreboard entries | see the last row | `EVAL.md`, continuing `EVAL_ARCHIVE.md` |
| storefront registry rows | **19,053** | counted in `dc_businesses.csv`, September export |
| expired licences in the second lane | **19,882** | counted in `dc_businesses_expired.csv` |
| rental properties | **26,262** | DHCD Rent Registry, 2026-09-01 export |
| recorded relationships | **77,683** | the residential index |
| manager names merged | **2,535 → 2,139** | 239 companies counted as 635 |
| wrong merges, storefronts | see the latest row in `EVAL.md` | against labelled data |

One more, kept in the column shape the test suite checks:

| measurement | housing licences | active business licences | share |
|---|---:|---:|---:|
| September housing exclusion | **37,007** | **70,429** | **52.5%** |

Read that aloud as 37,007 housing licences excluded out of 70,429 active, or
52.5%.

Three things must not be said out loud. Never give a lead count, because they
move when the sources are rebuilt — say "many", "some" or "none" instead. Never
give an hours-saved or efficiency number, because none exists. And never give a
figure that is not in the tables above; if you need one you do not have, say
you will measure it and follow up. That costs nothing, whereas a wrong number
in front of a COO costs the room.

---

## The one thing to get right

If the hour goes badly and only one moment lands, make it slide six — the CVS
refusal, and the required-quadrant recommendation that falls out of it. A
script that returns nothing, tells you exactly why, and hands you a fix is the
claim this project actually makes. Everything else is evidence for that one
sentence.
