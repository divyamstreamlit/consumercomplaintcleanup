# Verified demo inputs

Every row below was typed into the real reviewer app and the result read back
off the page, not predicted from the library. MEASURED 2026-09-13 against the
current `data/reference/` snapshots, through `streamlit.testing.v1.AppTest` in
**Look up one business** mode. Re-run with
`tests/test_app.py::test_residential_lane_renders_property_parties_through_the_ui`
and the three guards beside it; those pin the behaviour, this file pins the
script.

Every row was then re-verified on 2026-09-14 in a real browser, driving
`streamlit run app.py` on port 8501 rather than calling the script through
`AppTest`, and every figure below reproduced exactly. That pass is the one that
proves Streamlit boots and renders on this machine; `AppTest` exercises the
script without ever starting a server, so it cannot.

Two operational facts came out of that run and belong in the runbook. The
server needs **15-20 seconds** from launch before it answers on 8501, and the
residential index is built on the **first lookup** rather than at boot, so the
first search of the day costs a further **~10 seconds** and shows
`Running residential_index(...)` while it works. Launch the app and spend one
throwaway lookup before the room is watching.

Lead counts move when the sources are rebuilt. Treat them as "many / some /
none", not as numbers to say out loud.

## Residential lane

Type the name **`my landlord`** with each address. The name matters: the lane
routes on a declared category or a residential-sounding name, never on the
address alone, so a blank name sends every one of these to the storefront lane
instead.

**Personal data warning, added 2026-09-17.** Roughly 95% of rent-registry
property owners are natural persons. Any high-lead address therefore puts real
residents' names, and often their unit numbers, on the screen. The two addresses
marked **corporate-only** below are the only ones in the index (of those holding
6-40 parties, with a quadrant) where no party is a natural person. Prefer them.

| Type this | What appears | Why it is on the list |
|---|---|---|
| `945 Florida Ave NW` | 6 property leads, **corporate-only** | **The opener.** Zero personal names. Shows one owner filed three ways across two sources, plus JBG Smith as manager. Verified live 2026-09-17. |
| `310 Hamilton St NW` | 6 property leads, **corporate-only** | **The backup.** Zero personal names. One registered agent filed two ways. Verified live 2026-09-17. |
| `1010 Massachusetts Ave NW` | many property leads | The complete form of the teaching moment below. **Contains residents' names** — prefer stopping at the refusal. |
| `1711 Massachusetts Ave NW` | many property leads | Superseded as the opener: most leads of any address, and most of them are people. Emergency use only. |
| `1000 New Jersey Ave SE` | many property leads | Put a traceback on this page until 2026-09-13. Also personal names. |
| `2125 14th St NW` | many property leads | Also personal names. |

## The teaching moment

| Type this | What appears | Why it is on the list |
|---|---|---|
| `1010 Massachusetts Ave` | "No quadrant was given. The residential source holds this address as **1010 MASSACHUSETTS AVE NE** and **1010 MASSACHUSETTS AVE NW** — different buildings. Add the quadrant and search again…" | The tool has two candidate buildings, declines to pick, and names both. Then add `NW` and 50 leads appear. |

This pair is the strongest 30 seconds in the residential lane, and it is worth
typing deliberately rather than avoiding. A tool that returns nothing and says
why is the claim this project actually makes; a tool that guesses a landlord
from an incomplete address is the failure the whole lane is built to avoid.

Until 2026-09-13 the first half of that pair said *"no party in the local
residential source matched this property. This remains a manual research
item"* — a claim about the data, for a building the data holds under both
quadrants. The address was on the risk list for that reason. It is on the
script now.

## Deliberate empty states

| Type this | What appears | Why it is on the list |
|---|---|---|
| `99999 Nonexistent Ave` | "No party in the local residential source matched this property. This remains a manual research item." | Proves the message above is evidence-driven, not shown for every empty result. |
| `1010 Vermont Ave` | Names `1010 VERMONT AVE NW` | One of the 33 keys the fail-closed guard withheld outright. Reads identically to the common case, which is the point — the reviewer's next action is the same. |

## Storefront lane

| Type this | What appears | Why it is on the list |
|---|---|---|
| `Park View Apartments` + `1711 Massachusetts Ave NW` | Storefront lane. **MEDIUM**, entity `B9e528c0adf0b`, suggested name `CAMBRIDGE APARTMENTS LIMITED PARTNERSHIP` | A building-style **name** resolves in the registry, so the residential lane is suppressed by design. |

Two things about that row will draw a question, so have both answers ready.
The residential lane is not broken — a resolved storefront entity suppresses
it deliberately, because this lane fills the registry-excluded gap rather than
competing with a match the registry already made. And the suggested name is
not the name that was typed: MEDIUM is the tool saying it has a candidate it
will not assert, which is the confidence model working rather than failing.
Accepting or rejecting it is the reviewer's call, which is the entire point of
the screen.

## If the app will not start

An offline capture of all eight rows below sits at
`output/demo_capture/demo_capture.html` -- a self-contained page, openable
straight from `file://` with no server and no network. It holds what the app
rendered on 2026-09-14: every count, every message verbatim, and the first 12
records of each populated address in the order the app ranked them.

It is a fallback, not a substitute. Nothing in it recomputes, and the live
quadrant prompt is the demo's strongest thirty seconds -- prefer the real app
whenever it starts. Rebuild the page after any change to the sources or the
lane with `python output/demo_capture/build.py`.

It stays under `output/`, which is gitignored, because it carries real
residents' names beside their unit numbers. Do not move it into the tree.

## Do not type live

- **"Review a batch" against a file you have not pre-run.** Single lookup
  writes nothing; batch review writes a decision file under `output/`.
- Any address not on this list. The index holds 25,302 address keys and 24,857
  quadrant-less forms that resolve to a quadrant prompt; an unrehearsed one is
  more likely to produce an empty state than a lead, and explaining that live
  costs more than it gains.
