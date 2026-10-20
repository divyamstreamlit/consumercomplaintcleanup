# User flow and case-study notes

Source for the flow: `app.py`, `ui/review_batch.py`, `ui/decision_controls.py`,
`ui/bulk_clean.py`, `ui/single_lookup.py` and `src/review.py`, read on
2026-10-20. The flow was read from code and not walked through in a running
app, so screenshot each step before it goes into Figma.

## Who uses it

The consumer never touches this tool. A consumer types a business name and
address into the complaint form, and an OAG staffer (the reviewer) later
uploads an export of those entries. The reviewer is the only user, and the
design problem is review speed with no wrong merges.

## The flow, step by step (Review a batch)

1. **Open the app and pick a mode.** The sidebar asks "What do you want to
   do?" with three choices: Review a batch, Look up one business, Clean a
   large file.
2. **Enter a reviewer name.** Every decision is recorded under this name, and
   the decision buttons stay disabled until it is filled in.
3. **Upload a file.** The sidebar accepts CSV, Excel or JSON, or offers a
   bundled example file.
4. **Map columns.** A file with recognisable headers goes straight through
   with a one-line summary. Otherwise the reviewer maps columns, and the
   mapping is remembered for files with the same headers.
5. **Wait for matching.** A spinner reads "Matching complaints against the DC
   business registry…". Errors and a duplicate-complaint-ID warning appear
   here.
6. **Read the summary strip.** Three numbers: complaints, matched
   automatically, need a person. A progress bar shows "n of N reviewed".
7. **Optionally handle brand groups and held merges.** Two collapsed panels
   let the reviewer approve or reject proposed merges between brand names.
8. **Work the queue, one row at a time.** Each row carries a bucket label and
   a one-sentence blurb: Confirm or reject one match, Choose between
   locations, Quick check, Follow up a lead, Search needed, Nothing to match.
   The screen has two panes.
   - Left pane (evidence): what the consumer typed, a plain-English
     explanation of why the row was held back, and candidate businesses.
   - Right pane (decision, sticky): Prev/Next, a note field, and the buttons
     Confirm, None of these, Skip and Undo.
9. **Escape hatches inside a row.** "None of these — let me search" opens a
   registry search. "Teach this nickname" saves a reviewer-supplied alias.
   Housing complaints show property-party leads instead of storefront
   candidates.
10. **Optional bulk shortcut.** For the Quick check bucket, a checkbox ("I've
    reviewed these n rows and they look right") unlocks "Confirm all n".
11. **Export.** A collapsed panel offers the cleaned CSV, which keeps the
    original columns and adds `final_name`, `final_address`,
    `final_entity_id` and `review_status`.

### The other two modes

- **Look up one business:** type a name and an address, see one result with
  an explanation, and keep a session history that can be downloaded.
- **Clean a large file:** upload, wait (about a minute per 2,000 rows) with a
  progress bar and time estimate, then download two files: a cleaned CSV and
  a review-queue CSV. The queue file can be loaded back into Review a batch.

## Friction candidates to test (hypotheses, not findings)

Each item below is an inference from reading the code. None is measured with
users. Test them in sessions with a reviewer.

1. **Three modes before any context.** A new reviewer meets a mode choice
   before seeing what the tool does. Test whether the first screen should
   state the job and offer one primary path.
2. **Reviewer name is a hidden gate.** Buttons are disabled until a name is
   typed in the sidebar, and the reason may not be visible at the button.
3. **Upload lives in the sidebar, the work lives in the main pane.** The first
   action sits far from the area the eye is on.
4. **Queue order is the system's, not the reviewer's.** No filter or sort by
   bucket, and the reviewer sees one row at a time with no view of the whole
   queue.
5. **Bulk confirm relies on a self-attested checkbox.** The reviewer ticks "I
   reviewed these" without a forced look at the rows.
6. **Export is buried and carries no summary.** It is collapsed and gives no
   recap of decisions made, skipped or unresolved.
7. **Skip has no destination.** Skipped rows return to the queue, but the
   reviewer cannot park a row with a comment for a colleague.
8. **Two-session continuity.** Resuming depends on `complaint_id`; the
   duplicate-ID warning shows this fragility.

## Comparable tools and what they teach

Evidence quality varies. No published case study of an entity-resolution
review screen turned up, so most entries are vendor documentation or general
guidance. Treat the lessons as design prompts.

| Source | What it describes | Lesson for this tool |
|---|---|---|
| [Tamr: Reviewing Pairs](https://docs.tamr.com/new/docs/record-pairs-reviewer) and [Tamr Feb 2026 update](https://www.tamr.com/blog/tamr-updates-1-minute-february-2026) | Duplicate review shows high/medium/low confidence plus which fields match or partly match; bulk dismissal; reviewers who are unsure leave a comment instead of guessing | Show field-by-field match state; add "unsure, pass with comment" beside Skip; show confidence as a band |
| [Clinia resolution queue](https://docs.clinia.com/docs/resolution-outcome) | Each queue item poses a yes/no question: same entity or not | Frame Confirm-or-reject rows as a single question |
| [Knogin review queue](https://knogin.com/en/developers/domain-review-queue) | Confidence bands route work; approvals record a score and short justification; analytics on decision speed and overturn rate | Add a required reason for rejections; track time per row and override rate |
| [CFPB on gathering feedback](https://www.consumerfinance.gov/about-us/blog/improving-how-the-cfpb-gathers-feedback) | The bureau reports usability testing and a shorter path to the complaint form | Closest public-sector precedent for testing with real users; the consumer side of the same problem |
| [CFPB portal debate, 2026](https://www.knopnews2.com/2026/03/25/cfpb-complaint-portal-changes-spark-debate-over-consumer-access/) | Advocates object to extra screens before filing | Extra steps cost access; applies to any upstream form changes you propose |
| [GOV.UK: one thing per page](https://designnotes.blog.gov.uk/2015/07/03/one-thing-per-page/) and [GOV.UK Forms](https://gds.blog.gov.uk/2024/01/12/how-were-making-it-easier-to-access-government-forms-online/) | One question per page; a "Check your answers" page that users liked | The one-row-at-a-time queue matches this; add a check-your-decisions page before export |
| [Google PAIR guidebook](https://pair.withgoogle.com/guidebook) | Chapters on explainability, trust, feedback and control | Explain each suggestion in plain words (already done); decide when confidence is shown |
| Automation-bias research ([overview](https://arxiv.org/pdf/2303.03981)) | Suggestions can anchor reviewers; explicit debiasing prompts can feel like surveillance | Consider showing candidates before the top suggestion on risky rows; keep prompts subtle |
| [OpenRefine](https://www.softwareadvice.com/bi/openrefine-profile/) reviews | Praised for undo history and local processing; criticised as dated | Keep undo and local-only; invest in the visual layer |

Not found: a UX case study on CFPB's form, any Senzing reviewer interface
material, and Nielsen Norman Group guidance on triage queues. Search those
directly if the case study needs them.

## Suggested Figma case-study structure

1. Context: the consumer's messy entry and the reviewer's job.
2. Flow map: the eleven steps above, with the three modes as branches.
3. Annotated screens: one frame per step, friction candidates pinned on.
4. Comparable-tool table (above), trimmed to the three or four that matter.
5. Hypotheses to test and a test plan with two or three reviewers.
6. Proposed changes, ranked by effort against the number of rows affected.

## Observed in the running app (2026-10-20)

Walkthrough on `sample_complaints.csv` (synthetic, 40 rows) and one lookup.
Screens are in `docs/case-study-screens/`. No decisions were recorded.

- **Matching took about 30 to 40 seconds for 40 rows** on first load, with
  only a spinner on screen.
- **The queue opened with "8 of 16 reviewed" and row 1 already showing
  "Recorded: Corrected by reviewer".** Decisions from earlier sessions persist
  against the file, and nothing on screen says whose they are or when they
  were made.
- **One row fits one screen** at a tall viewport. At a normal laptop height
  the decision buttons sit below the fold unless the right pane stays sticky.
- **Clean a large file has no example picker.** The sidebar upload and the
  examples appear only in Review a batch, so a first-time visitor cannot try
  that mode without a file.
- **Lookup returned a MEDIUM match** for "the CVS on 14th" at 1403 14th St NW:
  CVS at 3100 14th St NW, explained as "right street, different building
  number". The "Other possible matches" list showed two unrelated businesses
  with scores of 85.5, which reads as noise next to a plausible first match.
- **Lookup repeats the full registry record, a history table and a CSV
  download** below one result, which buries the answer on a tall page.

## Second walkthrough: recorded decisions (2026-10-20)

Reviewer name "Design review" on `sample_complaints.csv`. Decisions recorded:
Starbucks at 2221 I St NW and two CVS rows ("cvs pharmacy #402", "C.V.S.")
as No match in registry, Starbucks at 1801 Connecticut Ave confirmed as the
1501 Connecticut Ave NW registration, and one CVS row skipped. Eight rows
were already decided before this session. The FigJam board holds 11 screens
and 14 numbered findings (F1 to F14) that cite these screens.

Additional observations, all from the running app:

- The queue opens on row 1 with 8 of 16 reviewed, not on the first undecided
  row.
- After a decision, the next row can show a green "Recorded" banner while the
  right pane says "Nothing picked yet" and Confirm is disabled.
- "Choose between locations" for a Starbucks lists unrelated businesses at the
  same address.
- Quick check preselects a building 1,700 numbers away from the complaint
  address and Confirm is one click.
- The export preview opens on internal columns (run_id, pipeline_version,
  reference_version); the reviewer's `final_*` columns sit off-screen.
- Switching modes and back clears the chosen example file.
