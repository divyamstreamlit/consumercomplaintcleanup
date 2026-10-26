# Demo shot list and case-study material

Every result below was observed on 2026-10-24. The run used the app's own path
(`ui.data.clustered_run`, which wraps `process_complaints_with_clusters`) on the
synthetic files. Single-lookup mode calls `process_complaints` directly. It gave
the same confidence and entity on every row listed here. Another agent had
uncommitted edits in `src/pipeline.py` and `ui/`, so these results describe the
working tree, not a commit. Re-run before filming.

Only `data/synthetic/*.csv` and public registry data appear below. No file in
`data/raw/` was read.

## 1. Shot list

Batch mode puts only held rows in the queue. HIGH rows show up as a count
("matched automatically") and never one by one. Shots 1 to 3 therefore use
**Look up one business**. Shots 4 to 6 work in either mode.

| # | Story | File, complaint, entered name, entered address | Observed result | Why it plays well |
|---|---|---|---|---|
| 1 | A typo resolved with confidence | `eval_dirty_cases_2.csv`, C112, "Wallgreens", "1325 14th St NW" | HIGH, `BL400325809893`, "Walgreens Specialty Pharmacy #15298" | A double-l typo still lands on the right store. The alternates list shows other Walgreens at a lower score (85.3). |
| 1b | Spare typo shots | `eval_dirty_cases_3.csv`: C301 "Pupatella Pizzaa" @ "301 Massachusetts Ave NE"; C321 "Starbcuks" @ "1501 Connecticut Ave NW" | Both HIGH. C301 gives `BL931324000180`. C321 gives `BL39304069` | Same story, other brands. |
| 2 | A chain told apart by address | `eval_dirty_cases_1.csv`: C001 "CVS on 14th street" @ "3100 14th NW"; C037 "CVS near Eastern Market" @ "661 Pennsylvania Ave SE" | C001 HIGH `BL400316901054` ("CVS/ PHARMACY # 17333"). C037 HIGH `BL70101483` ("CVS#1338") | The registry holds 47 rows with CVS in the name. The same brand lands on two different stores because the address differs. Type both back to back. C037 carries the note `approved_entity_group_tie_break`, so a curated mapping helped. Say so if asked. |
| 3 | A nickname expanded | `api_test_cases.csv`: C807 "Le Dip" @ "1601 14th St NW"; C801 "CYM Deli" @ "1143 New Hampshire Ave NW"; C812 "BP Takoma" @ "235 Carroll St NW 1st Floor" | All HIGH. `BL931313000167` "LE DIPLOMATE"; `BL931323000134` "Call Your Mother Deli"; `BL931318000106` "BUSBOYS AND POETS-TAKOMA" | A curated alias table (`src/aliases.py`) expands the shorthand. The address checks still gate the result. The file's own labels say MEDIUM for these rows, and the app returns HIGH. See caveat A. |
| 4 | Held for REVIEW, with suggestions and an English reason | `eval_dirty_cases_2.csv`, C103, "the CVS by Eastern Market", "Pennsylvania Ave SE near 7th" | REVIEW, bucket "confirm", note `quadrant_conflict`. No entity chosen. Three CVS suggestions on Pennsylvania Ave SE, one of them `CVS#1338` at 661 Pennsylvania Ave SE | The on-screen reason reads "The name matches a registered business, but the quadrant doesn't," and goes on to say DC reuses street numbers across four quadrants. The tool names its doubt instead of guessing. |
| 4b | Alternate REVIEW shot | `eval_dirty_cases_2.csv`, C121, "Safeway 1701 Corcoran SE", "1701 Corcoran St SE" | REVIEW. Top suggestion is `Safeway #923` at 1701 Corcoran St NW, reason "direction conflict: entered SE, registry NW" in bold | The quadrant evidence is visible. The English box, though, says "More than one registered business fits this name," which does not match that story. Prefer shot 4. |
| 5 | A correct NO_MATCH | `sample_complaints.csv`, C040, "XYZ Consulting Nonexistent", "123 Fake St NW" | NO_MATCH, bucket "discard". Reason: "Neither the name nor the address gave the tool anything to work with." | The tool refuses to invent a business. A second option is `eval_dirty_cases_1.csv` C041 "some grocery store" @ "DC", with the same result. |
| 6 | A tenant complaint routed to property leads | `tenant_cases_v1.csv`, T005, "Franklin Group, the apartment management company", "2317 Marion Barry Ave SE" | Housing lane. Badge reads NO_MATCH. Four property records: Franklin Group Companies (property manager), Woodmont Crossing Manager, LLC (owner), WOODMONT CROSSING INVESTOR, LLC. (licensee), COGENCY GLOBAL INC. (registered agent) | Four roles on one building, none merged. All four parties are companies. The storefront registry has no answer, and the housing lane supplies leads. Backup: T004, "Project 1 LLC, my landlord", "150 Joliet St SW" (two corporate records from two sources). |

### Rows tried and dropped

| Row | Why it was dropped |
|---|---|
| `sample_complaints.csv` C002, "cvs pharmacy #402", "1403 14th st nw" | Observed MEDIUM, not HIGH. The entity is right (`BL400316901054`), but the note is `house_number_mismatch`: 1403 does not match the registry's 3100 14th St NW. The tool is right to hold it. It cannot carry a "resolved HIGH" story. It does make a fine MEDIUM shot ("right street, different building number"). |
| `tenant_cases_v1.csv` T001 and T022 | Both route correctly. Each lists a registered-agent field with a person's name ("Charles Thornton", "HANA HILSENRATH"). Skipped for privacy. |
| `eval_dirty_cases_1.csv` C007, "Starbucks at the train station" | REVIEW as expected. All three suggestions are other Union Station tenants (Special Events, Taco Bell, Halal Guys). A viewer will ask why none is a Starbucks. |

### Caveats to know before filming

- **A. Stale labels in `api_test_cases.csv`.** Its `expected_outcome` says MEDIUM
  for the nickname and abbreviation rows. The app returns HIGH. The file is not
  one of the four Tier A suites, so nothing flags the gap. Never show its label
  column beside a result.
- **B. Answer keys on screen.** The label files carry `expected_entity_id` and
  `expected_outcome` columns. For batch scenes, use `sample_complaints.csv`. It
  has only three columns.
- **C. Housing rows can carry real people.** The tenant file's notes say 95.4%
  of residential owners are natural persons. Use T005 or T004 only, and look at
  the screen before recording.

## 2. Suggested video script (about 2 minutes 30 seconds)

Start the app with `.venv/bin/python -m streamlit run app.py`. Wait 20 seconds.
Run one throwaway lookup first. The housing index builds on the first lookup and
takes about 10 seconds (`docs/DEMO_INPUTS.md`).

| Time | Scene | Mode and file | Click | Voiceover |
|---|---|---|---|---|
| 0:00 | The problem | Masthead or a title slide | None | "Consumers type business names the way they speak. Staff at the Office of the Attorney General must match each one to DC's business registry." |
| 0:15 | A typo, resolved | Look up one business | Type "Wallgreens" and "1325 14th St NW", press Resolve | "A double-l typo. The tool returns the right Walgreens, rated HIGH, and shows the runners-up it rejected." |
| 0:35 | A chain, told apart | Look up one business | Type the two CVS rows (shot 2) | "Forty-seven registry rows mention CVS. The address picks the store." |
| 0:55 | A nickname | Look up one business | Type "Le Dip" and its address | "Local shorthand comes from a curated alias table. The address checks still apply." |
| 1:10 | Doubt, said out loud | Look up one business | Type shot 4 | "Here the tool holds back. The name matches, but the quadrant conflicts. It says why, and lists branches for a person to pick." |
| 1:35 | Batch review | Review a batch, `sample_complaints.csv` | Choose the file, read the three counters | "Forty complaints. Twenty-four matched automatically. Sixteen need a person." |
| 1:55 | A correct refusal | Same batch | Click through the queue to "XYZ Consulting" | "Nothing in the registry fits, and the tool does not make something up." |
| 2:05 | Housing | Look up one business | Type shot 6 | "A tenant complaint goes to a separate lane. Owners, managers and agents appear as separate roles, and the tool never merges them." |
| 2:25 | Close | Scoreboard slide | None | "Wrong merges on the clustering benchmark: 0.00%. Every change is scored against fixed labels." |

Type a name into "Reviewer name" before the batch scene. The decision buttons
stay disabled until the field is filled.

The batch counters (40 total, 24 matched automatically, 16 need a person) come
from `queue_metrics` on the `sample_complaints.csv` result.

## 3. Evaluation story numbers

The live numbers come from one command run on 2026-10-24:
`PYTHONPATH=. .venv/bin/python scripts/eval_row.py --tier-b`. It prints and
writes nothing. Its output was `Tier A  44/44 45/45 21/21 90/90 = 200/200
(meets target)` and `Tier B  wrong-merge 0.00% · missed-merge 0.90% ·
count-exact 99.24% · location 84.15%`, with zero changes against the stored
baseline.

**(a) Tier A, per suite.** Targets come from `eval/targets.json`. Pass counts
come from the live run. I also ran `scripts/eval_against_labels.py` once per
file, and it printed the same four totals.

| Suite (file in `data/synthetic/`) | Target | Live pass |
|---|---|---|
| `eval_dirty_cases_1.csv` | 44 | 44/44 |
| `eval_dirty_cases_2.csv` | 45 | 45/45 |
| `eval_dirty_cases_3.csv` | 21 | 21/21 |
| `adversarial_cases_codex_3_address_alternates.csv` | 90 | 90/90 |
| Total | 200 | 200/200 |

`eval/targets.json` also sets `pytest_floor` at 1675. I did not run pytest.

**(b) Tier B, wrong merge apart from missed merge.** EVAL.md rule 3 requires
the two to be reported apart.

| Metric | Live value | Same value in EVAL.md |
|---|---|---|
| Wrong-merge rate (two businesses counted as one) | 0.00% | row 151 |
| Missed-merge rate (variants left apart) | 0.90% | row 151 |
| Count-exact | 99.24% | row 151 |
| Location | 84.15% | row 151 |

**(c) Series over time.** The file is `docs/portfolio/scoreboard_series.csv`. It
keeps only rows where a Tier B number changed, plus the latest row. Rows 2 to 5
and 16 come from `EVAL_ARCHIVE.md`. Rows 135 to 151 come from `EVAL.md`.

| Row | Date | Wrong-merge | Missed-merge | Count-exact |
|---|---|---|---|---|
| 2 | 2026-07-26 | 0.01% | 14.31% | 95.76% |
| 3 | 2026-07-27 | 0.58% | 13.28% | 95.16% |
| 4 | 2026-07-27 | 0.98% | 4.55% | 89.26% |
| 5 | 2026-07-28 | 0.95% | 0.32% | 89.11% |
| 16 | 2026-08-15 | 0.47% | 0.98% | 98.03% |
| 135 | 2026-10-10 | 0.43% | 0.98% | 98.94% |
| 137 | 2026-10-10 | 0.02% | 0.90% | 98.64% |
| 138 | 2026-10-10 | 0.00% | 0.90% | 99.24% |
| 151 | 2026-10-18 | 0.00% | 0.90% | 99.24% |

Chart advice. Plot wrong-merge and missed-merge as two lines on one axis, and
never as a blend. Label row 2 "baseline": it is a stem-only bar, not a
clusterer. Row 4 is an owner-approved trade. Wrong-merge rose to 0.98%, under a
1.10% ceiling, to cut missed-merge from 13.28% to 4.55% (EVAL_ARCHIVE.md row 4
notes). Rows 6 to 15 and 17 to 134 repeat these numbers and add no points.

Tier A has no clean long series. The early suites had five files and 251 rows
(row 0: `44/45, 45/45, 21/21, 84/90, 46/50`). The label sets changed later, so
only the 200-row count compares across time: 199/200 at row 99, then 200/200
from row 100 through row 151 (EVAL.md).

## 4. Hard-problem story candidates

**A. One fuzzy score that treated "contains" as "matches".** The matcher used a
library score called WRatio. It rates any string found inside another as 90,
even a single letter. `WRatio("MAKETTO", "A")` returned 90 when I ran it today.
That plateau sat behind 46 of the 48 wrong brand merges on the benchmark, and it
filled the "other possible matches" list with junk such as "a" and "M". The fix
was not a new score. The team added a structural veto, then an admission guard
that checks the distinctive words. Wrong-merge fell from 0.47% to 0.00% across
EVAL.md rows 135 to 138. Sources: memory note `project_oag_wratio_containment`
(measured 2026-10-06), EVAL.md rows 135, 137, 138.

**B. A tool that must be right more than it must be fast.** A wrong merge can
inflate a count that supports legal action. A missed merge only fails to add
value. So the project reports both numbers and never blends them. The benchmark
records one deliberate trade: at row 4 the owner accepted wrong-merge up to
1.10% to cut missed-merge from 13.28% to 4.55%. Later rows brought wrong merges
down without giving the gain back. Decisions D9 and D10 in `ARCHITECTURE.md`
carry the same stance. Only a HIGH match exports without review, and a
complaint with no house number can never be HIGH.

**C. Confident, wrong diagnoses, and the habit that stops them.**
`docs/DIAGNOSIS_FAILURE_CATALOGUE.md` records 39 stated causes that later
measurement overturned. Of these, 32 were false when written. One example is a
config comment that justified a threshold with "CVS 47", a count taken over a
corrupted population. Another is row 3, which claimed to beat the baseline by
reporting one error direction alone. The project answered with a rule: any claim
about why a row lands where it does is tagged MEASURED, INHERITED or INFERRED,
and a repo skill forces a check before anyone builds on it. A hiring manager
sees engineering judgment here, not only code.

Optional fourth: **housing stays property-first** (D7). The owner ruled that
"housing and storefronts can be shown side by side but not merged." Owners,
managers and agents stay separate dated roles on a property, and a housing
candidate never sets the matched entity. That ruling explains the NO_MATCH badge
beside property leads in shot 6.

## 5. Punch list: screens that may look broken or confusing on camera

Read from `app.py` and `ui/`. I did not run the app in a browser, and I fixed
nothing.

1. **HIGH rows are invisible in Review a batch.** They appear only as a
   counter, so a viewer sees no automatic match. Film those shots in Look up one
   business.
2. **NO_MATCH badge on a routed housing row.** The badge text says "No confident
   candidate found" while four property records sit below it
   (`ui/single_lookup.py`, `CONFIDENCE_STYLE` in `ui/styles.py`). Narrate it.
3. **The suggested name often echoes the typed input.** On REVIEW and NO_MATCH
   rows, "Suggested name" is the entered text in capitals ("THE CVS BY EASTERN
   MARKET", "XYZ CONSULTING NONEXISTENT"). It reads like a match that was not
   made.
4. **Look up mode shows the English explanation only when a resolution note
   exists** (`if note and pd.notna(note)` in `ui/single_lookup.py`). C121 has no
   note, so Look up mode shows no explanation box. Batch mode shows one. C103
   has a note and shows it in both.
5. **Explanation text can contradict the suggestions.** C121's text says "More
   than one registered business fits this name," while its suggestions show a
   quadrant conflict. C009 and C039 ("Whole Foods P Street", "Whole Foods
   downtown") say "Nothing in the registry came close enough," yet Whole Foods
   rows resolve elsewhere in the same files (C012 in `sample_complaints.csv`).
6. **The session history table dumps every column.** `st.dataframe(history_df)`
   in `ui/single_lookup.py` includes the raw JSON in `residential_candidates`.
   After a tenant lookup, that table and the CSV download carry party names and
   mailing addresses. Clear the history after a housing shot, or crop.
7. **Label files expose answer keys.** Choosing an eval file loads its
   `expected_*` columns. The raw-row view (`ui/decision_controls.py`, line 311,
   `row.to_frame().T`) may show them. Use `sample_complaints.csv`.
8. **The sample picker lists every file in `data/synthetic/`.** That includes
   `eval_stress_cases_v1_150.csv`, whose headers (`case_id`, `entered_name`)
   differ. Calling `clustered_run` on it directly raised "missing required
   column(s): entered_business_name". The app inserts a column-mapping step
   (`render_column_mapping_ui`) first. I did not test that screen, so check it
   before you show the picker.
9. **First-use delays.** The server needs 15 to 20 seconds to boot, and the
   housing index builds on the first lookup (about 10 seconds, per
   `docs/DEMO_INPUTS.md`). A cold start looks like a hang.
10. **Reviewer-name gate.** Decision buttons stay disabled, and a red
    "Required before you can decide" label shows, until a name is typed
    (`app.py`, `ui/components.py`). Fill it before recording.
11. **Demo mode is in flux.** The working tree has uncommitted `OAG_DEMO_MODE`
    edits in `src/config.py`, `app.py` and `ui/review_batch.py`. They hide
    uploads and the large-file mode and add a banner. Re-check the sidebar after
    they land. Also decide whether to show the "Ask AI" and "Search expired
    licences" buttons that appear on held rows.
