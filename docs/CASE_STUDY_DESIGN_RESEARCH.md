# Case-study design research

This note answers three questions about turning `docs/USER_FLOW_CASE_STUDY.md`
into a Figma and FigJam case study. Each claim carries a URL. Sources are
tagged **[primary]** (the publisher's own documentation or research),
**[vendor]** (a company describing its own product) or **[secondary]** (a
summary by someone else). Several search results were summaries and not full
pages; the notes say which pages were read in full. Nothing was installed and
no Figma file was touched.

## Summary and recommended outline

The best-supported advice is consistent across sources. A case study states
the problem and the author's role, shows the reasoning behind each step
including discarded options, admits what was not measured, and ends on
outcomes or next steps. For this project the outcomes do not exist yet, so the
study should end on a test plan and ranked proposals, and say so on its first
page.

Recommended outline, in canvas order:

1. **Cover and honesty box.** Problem in two sentences, your role, and a
   three-line "evidence status" box: read from code, not yet walked through,
   not yet tested with reviewers.
2. **Context.** The consumer's messy entry, the reviewer's job, and the
   constraint that real complaint data cannot appear on the canvas.
3. **Flow map (FigJam).** The eleven steps with the two other modes as
   branches. Each step carries a number that repeats on its screen.
4. **Annotated screens (Figma).** One frame per step, same numbers, friction
   candidates pinned on, states shown beside the happy path.
5. **Hypotheses register.** One row per friction candidate, with the evidence
   type (code reading, heuristic review, comparable tool) and a "what would
   change my mind" line.
6. **Comparables.** Three or four rows from the existing table, tagged by
   source quality.
7. **Test plan.** Two or three reviewers, scenario tasks, what is measured.
8. **Proposals.** Ranked by effort against rows affected, each linked back to
   a hypothesis number.

## Question 1: structure of a case study for an internal expert tool

### Sources reviewed

**Nielsen Norman Group, "5 Steps to Creating a UX-Design Portfolio"
[primary, read in full]**
(https://www.nngroup.com/articles/ux-design-portfolios/). The article asks
each case study to cover the problem or hypothesis, your role, how you reached
the solution, whether it worked, the concepts you dropped, the effect, and what
you learned. It wants the messy middle shown and keeps each study scannable.
It recommends roughly three to five detailed studies, and it says that work
never built should be presented as explored alternatives with the reasoning.
Copy the "dropped concepts" and "what you learned" slots. The supporting
survey of 204 hiring professionals is summarised on the NN/g hiring video
page (https://www.nngroup.com/videos/ux-portfolios-hiring/) [primary,
search summary only].

**NN/g, "UX Strategies for Complex-Application Design" [primary, read in
full]** (https://www.nngroup.com/articles/strategies-complex-application-design/).
This is not a portfolio guide; it is the closest primary source on studying
expert tools when experts are scarce. It recommends learning the domain before
the app, observing real work, triangulating across roles, using low-fidelity
prototypes, setting regulatory and workflow constraints before ideation, and
using internal proxies early while acknowledging their limits. Copy the
proxy-with-limits framing for your own position as designer-analyst. A
companion piece on user types
(https://www.nngroup.com/articles/complex-apps-users/) [primary, search
summary only] argues against a novice/expert binary; use it to describe the
reviewer as a domain expert who is new to this software.

**Interaction Design Foundation, UX case-study articles [primary for IDF's
own advice, search summary only]**
(https://www.interaction-design.org/literature/article/how-to-write-the-beginning-of-your-ux-case-study
and
https://www.interaction-design.org/literature/article/how-to-write-the-middle-or-process-part-of-your-case-study).
IDF advises a short opening (problem, solution, role) because readers skim,
a process section that explains why each step was taken, a testing and
iteration section, and a results ending. It also advises asking permission and
anonymising client data before publishing. Copy the opening and the
"I did this, but why?" test for every process step. IDF is a training vendor,
so treat the advice as practitioner guidance and not research.

**USDS, Caseflow Certification case study [primary, read in full]**
(https://www.usds.gov/report-to-congress/2016/veterans-disability-claims/).
The structure is Challenge, Impact Summary, Solution (with a success-criteria
table, timeline and screenshots), then Process and Lessons Learned. It is
good because it gives numbers, says the goal was still in progress, and states
what the team would repeat. Copy the success-criteria table: for your study it
becomes the "how we would know" table for each proposal. The report is
self-published by the agency, so its figures are self-reported. A further
USDS staff-tool example, the asylum officer tool, appears in the 2020 impact
report (https://www.usds.gov/resources/USDS-Impact-Report-2020.pdf) [primary,
search summary only; the search text cites over 100 usability sessions].

**18F Methods [primary, search summary only]**
(https://methods.18f.gov/ and https://methods.18f.gov/discover/). This is a
method catalogue, not a case study. It groups work into Discover, Decide, Make
and Validate, and files hypothesis-forming under Decide and hypothesis-testing
under Validate. Copy the four-phase labels as section tags so a reader sees
that your study stops after Decide. Its heuristic-evaluation page
(listed under the same site) describes a three-to-five person review by people
who are usually not the users; that fits your situation exactly.

**GOV.UK Service Manual, user research in discovery [primary, search summary
only]**
(https://www.gov.uk/service-manual/user-research/user-research-in-discovery).
It says discovery should cover the people who deliver a service, such as
caseworkers, and that four to eight participants per round usually suffice.
Copy the numbers into your test plan. The service-manual guidance also warns
against using your own staff to test the public-facing part of a service;
that warning does not apply here because the reviewer is the intended user.

### What I could not find

- A full 18F case study of an internal staff review tool. A targeted search
  returned nothing.
- A Code for America case study with a published structure and outcome
  numbers for a caseworker-facing tool. The material found describes process
  and goals (https://codeforamerica.org/news/design-principles-that-put-people-at-the-center/,
  search summary only) but I saw no outcome metrics, so I do not recommend
  copying a structure from it.
- A UX Collective or Bootcamp case study of an internal admin tool built
  without user access. The search returned only generic heuristic-evaluation
  material. One vendor write-up of a private-equity BI tool exists
  (https://imaginet.com/2023/case-study-delight-users-maximize-adoption-ux-design/)
  [vendor]; it is thin and I do not recommend it as a model.

### Limited research access

Say the limit on the first page and name the substitute. NN/g's complex-app
strategies page endorses internal proxies, scenario-based reviews and
low-fidelity prototypes when experts are scarce, provided the limits are
stated (URL above). The 18F heuristic-evaluation guidance supplies a method
that needs no users, and the Ally write-up of heuristic evaluation notes that
it does not replace testing with the target audience
(https://www.ally.com/tech/fast-effective-ux-wins-with-heuristic-evaluations)
[vendor, search summary only]. Your own sources, in descending strength, are:
the code (what the interface does), a heuristic review (what it likely costs
a reviewer), comparables (what others did), and reviewer testimony (not yet
collected).

### Hypotheses versus findings

Label every statement with one of three tags: **Observed** (seen in a running
screen), **Inferred** (read from code or a heuristic), **Tested** (a reviewer
did it). Your flow document already calls its eight friction items hypotheses;
carry that into Figma as a visible tag on each pin. The USDS case study models
the honest ending: it reports unfinished goals beside the wins (URL above).
This repo's own `AGENTS.md` already requires a MEASURED, INHERITED or
INFERRED tag for claims about mechanism; reuse the same three words for
design claims if you want one vocabulary across the repo.

### Process versus outcome

NN/g wants process and reasoning to carry the story, and wants the shipped
result and its effect too (URL above). Because this study has no shipped
outcome, weight it roughly three-quarters process (flow, screens, hypotheses,
comparables) and one-quarter forward-looking (test plan, proposals with
success criteria). Do not invent an outcome. The USDS success-criteria table
is the right placeholder: it states the target and leaves the status column
open.

## Question 2: notes, comments and annotations in Figma and FigJam

All facts in this section come from Figma's help center. Pages marked
[read] were fetched in full; pages marked [summary] were seen only through a
search summary.

### What each tool is for

| Tool | Where | Use it for | Source |
|---|---|---|---|
| Comment | Figma Design and FigJam; press C | A question or a review request addressed to a person, with a thread that can be resolved | [read] https://help.figma.com/hc/en-us/articles/360041547593-View-and-manage-comments and https://help.figma.com/hc/en-us/articles/1500004290941-Comments-in-FigJam |
| Sticky note | FigJam; press S | A permanent part of the analysis: a friction point, assumption or opportunity that should stay in the board | [read] https://help.figma.com/hc/en-us/articles/1500004362321-Guide-to-FigJam |
| Stamp | FigJam; press E | Quick reactions from reviewers (agree, question, priority) placed on an object | [read] same Guide to FigJam; keyboard behaviour [summary] https://help.figma.com/hc/en-us/articles/15300412458647-Explore-FigJam-files |
| Section | FigJam (Shift+S) | Grouping one flow step with its notes, and linking a reviewer straight to it | [read] Guide to FigJam; the link-to-section claim is [summary] from Explore FigJam files |
| Connector | FigJam | The flow itself, and arrows from a note to what it describes | [read] Guide to FigJam |
| Annotation | Figma Design and Dev Mode; Shift+T | A note attached to a specific layer, with categories and colour | [read] https://help.figma.com/hc/en-us/articles/20774752502935-Add-measurements-and-annotate-designs |

Comments and stickies differ in lifespan. A comment is a conversation that
should end in a resolved thread; a sticky is content that should still make
sense when a stranger opens the file. Put hypotheses and legend items on
stickies and annotations, and put questions to reviewers in comments.

### Details that affect your choices

- Anyone with at least view access can add, view and reply to comments in
  Figma Design on any plan [read]. In FigJam, anyone with view or edit access
  can comment and resolve, and only the author can edit or delete a comment
  [read].
- Design-file comments attach to top-level frames, components and groups, not
  to nested layers [summary]
  (https://help.figma.com/hc/en-us/articles/360041068574-Add-comments-to-files).
  Keep each step as its own top-level frame so a comment lands on the step and
  not on the page.
- Comments accept @mentions, and a mentioned person sees the thread under
  "Only your threads" [read]. Resolving hides a thread but a "Show resolved
  comments" filter restores it [read]. Deleting a comment is permanent, and
  deleting one with replies removes the whole thread [read].
- A comment is capped at 100 per hour per person and carries up to five images
  or GIFs [summary] (Add comments to files). A short GIF of a recorded step
  can therefore sit inside a thread; whether it displays acceptably is
  untested.
- Annotations need a paid plan, a Full seat and edit access to add; Full and
  Dev seats with view access can read them [read]. Four preset categories
  exist (Development, Interaction, Accessibility, Content), and editors can
  rename or add categories per file [read]. Nothing I read says FigJam has
  annotations, so use stickies there.
- If the file sits on a free plan, annotations are unavailable. Fall back to
  a numbered sticky or a coloured text layer beside the frame, and keep the
  legend identical.

### Recommended legend

Define five labels once, in a legend section at the top of both files, and
reuse the same colours and one-letter codes everywhere. The set is my
recommendation, not a Figma feature. If annotations are available, create the
same five as custom annotation categories.

| Code | Label | Meaning | Evidence tag it must carry |
|---|---|---|---|
| F | Friction | A point where the reviewer likely slows down or errs | Observed, Inferred or Tested |
| A | Assumption | Something the analysis takes as true without checking | Inferred |
| Q | Question | Something a reviewer or the owner should answer | none; becomes a comment |
| O | Opportunity | A proposed change | links to its F number |
| R | Rule | A fixed constraint (policy, data, platform) the design must keep | source cited |

Number items by step and type, for example `3-F1`, so a comment can say
"re 3-F1" and a reader can find it.

### Pinning a hypothesis to a frame

Use three layers of attachment. First, put the numbered flow step on the
frame name (`03 Upload`). Second, place the hypothesis sticky or annotation on
the frame it concerns, with the legend code and the evidence tag. Third, add
one comment on the frame only when you need an answer; link the hypothesis ID
in the comment so the thread ends in a recorded decision. Keep stickies
outside the frame edge so they do not cover the screen, and join each to its
target with a short connector.

### Running a stakeholder review

Etiquette that follows from the mechanics above, with the recommendations
labelled as mine:

- Send a section link, not the whole file, so a reviewer opens at the right
  place [summary: Explore FigJam files].
- State the ask per frame in one comment: "Is this how you decide?" Reviewers
  reply in-thread. Resolve a thread only after you record the outcome on the
  hypothesis sticky (my recommendation; Figma only documents that resolve
  hides a thread).
- Use @mentions to route a question to one person; unmentioned comments may
  go unseen [read].
- Do not delete threads. Deletion is permanent and cannot be restored from
  version history [read]. Resolve instead.
- Use stamps for fast polling on priorities, and comments for reasoning.
- Sharing: invite by email with can view for reviewers, because view access
  already allows commenting [read]; give can edit only to co-authors.
  Folder-level access passes down to files, and file-level invites do not
  [summary]
  (https://help.figma.com/hc/en-us/articles/35361119554711-File-and-folder-permissions).
  Organisation admins can disable public link sharing
  [summary]
  (https://help.figma.com/hc/en-us/articles/1500007609322-Guide-to-sharing-and-permissions).
  Check this before sending a link to anyone outside OAG, and confirm with
  OAG whether any file may leave its approved tools at all.

## Question 3: getting the running app into Figma

### Methods

| Method | Status | Notes |
|---|---|---|
| Manual screenshots, pasted as image fills | Not documented by a source I fetched; ordinary practice | Cheapest and fully controlled. Capture each state yourself and crop. |
| Figma MCP live-UI capture | **Verified in official docs** | See below. |
| html.to.design plugin and Chrome extension | **Vendor docs only; not verified by Figma** | See below. |
| Loom or GIF | **Not verified** | No source consulted covers it; only the comment-attachment limit above is documented. |

**Figma MCP capture [primary, read in full]**
(https://developers.figma.com/docs/figma-mcp-server/code-to-canvas/). With the
remote Figma MCP server connected to a supported client, the agent adds a
script, opens a browser window on the running app, and captures a screen or a
multi-step flow into editable layers, in a new file, an existing file, or the
clipboard. A browser toolbar lets you capture other states. Limits stated by
Figma: the layers are flat and not linked to a design system, writing to an
existing file needs edit access, and the feature needs a plan that includes
the MCP server and the Figma Design product. The help-center guide says the
feature covers production, staging or localhost pages
(https://help.figma.com/hc/en-us/articles/32132100833559-Guide-to-the-Figma-MCP-server)
[primary, read in full]. Figma's two pages list supported clients differently;
the developer docs name more clients than the help article's summary did, and
the help page defers to a catalogue (https://www.figma.com/mcp-catalog), so
check the catalogue for your client. The Streamlit app is a local server, so
it fits the localhost path. I did not run the capture.

**html.to.design [vendor]**
(https://html.to.design/docs/free-features and
https://html.to.design/blog/how-to-convert-website-into-figma-designs). The
vendor says a companion Chrome extension captures what the browser renders,
including local and login-gated pages, and sends it to the Figma plugin, with
desktop, tablet and mobile widths. The free plan includes the main import
features, and bulk import and unlimited imports need the paid plan. This
comes from the vendor's own pages and I did not test it; whether it copes with
Streamlit's dynamic widgets is unknown. The plugin and extension are
installs, so ask the owner before adding them.

### Layout on the canvas

These are design recommendations, not sourced claims.

- Place the FigJam flow and the Figma screens in two files, and link each flow
  step to its frame with the step number. If a single file is preferred, keep
  the flow on its own page above the screens.
- Lay screens in one row left to right in flow order, with the numbered step
  on each frame name. Put states beneath the happy path in the same column, so
  a column answers "what can step 8 look like".
- Draw numbered circles on the screen, matching the legend numbers, and keep
  the explanation in the side notes and not on the image.
- For the proposals, use before and after frames side by side, with the
  hypothesis ID above each pair. Label every "after" frame "Proposal, not
  built".

### States to show

For each step that has one, capture or mock these states, using the
app's existing wording where possible (the flow document lists the spinner
text and the duplicate-ID warning):

- **Empty**: no file uploaded; no queue left.
- **Loading**: the matching spinner and the large-file progress bar.
- **Error and warning**: the duplicate complaint-ID warning, a failed upload.
- **Disabled**: decision buttons before a reviewer name is entered (friction
  candidate 2 turns on this state).
- **Decided and skipped**: after Confirm, None of these, Skip and Undo.
- **Done**: queue finished and export panel open.

### Real client data caution

The app handles real complaint data, and screenshots are copies. A Figma file
shared with reviewers, stored in a team, or captured through an MCP client is
data leaving the machine. Use the bundled example file for every capture and
check each frame for real names, addresses or complaint IDs before sharing;
repository data under `data/` and `output/` must not appear. NN/g's
guidance on confidentiality is to redact, blur or recreate with placeholder
content (https://www.nngroup.com/articles/ux-design-portfolios/), and IDF
advises permission and anonymisation before publishing
(https://www.interaction-design.org/literature/article/how-to-write-the-beginning-of-your-ux-case-study).
The MCP capture path adds a second risk: the client reads the page it
captures, so point it only at a session loaded with the example file. Whether
OAG allows its tool screens on a third-party service at all is a question for
the owner, not something these sources settle.

## Sources

Primary, read in full:

- https://www.nngroup.com/articles/ux-design-portfolios/
- https://www.nngroup.com/articles/strategies-complex-application-design/
- https://www.usds.gov/report-to-congress/2016/veterans-disability-claims/
- https://help.figma.com/hc/en-us/articles/360041547593-View-and-manage-comments
- https://help.figma.com/hc/en-us/articles/1500004290941-Comments-in-FigJam
- https://help.figma.com/hc/en-us/articles/1500004362321-Guide-to-FigJam
- https://help.figma.com/hc/en-us/articles/20774752502935-Add-measurements-and-annotate-designs
- https://help.figma.com/hc/en-us/articles/32132100833559-Guide-to-the-Figma-MCP-server
- https://developers.figma.com/docs/figma-mcp-server/code-to-canvas/

Primary, search summary only (not opened):

- https://www.nngroup.com/videos/ux-portfolios-hiring/
- https://www.nngroup.com/articles/complex-apps-users/
- https://www.usds.gov/resources/USDS-Impact-Report-2020.pdf
- https://methods.18f.gov/ and https://methods.18f.gov/discover/
- https://www.gov.uk/service-manual/user-research/user-research-in-discovery
- https://www.interaction-design.org/literature/article/how-to-write-the-beginning-of-your-ux-case-study
- https://www.interaction-design.org/literature/article/how-to-write-the-middle-or-process-part-of-your-case-study
- https://codeforamerica.org/news/design-principles-that-put-people-at-the-center/
- https://help.figma.com/hc/en-us/articles/360041068574-Add-comments-to-files
- https://help.figma.com/hc/en-us/articles/15300412458647-Explore-FigJam-files
- https://help.figma.com/hc/en-us/articles/1500007609322-Guide-to-sharing-and-permissions
- https://help.figma.com/hc/en-us/articles/35361119554711-File-and-folder-permissions

Vendor:

- https://html.to.design/docs/free-features (read)
- https://html.to.design/blog/how-to-convert-website-into-figma-designs (summary)
- https://www.ally.com/tech/fast-effective-ux-wins-with-heuristic-evaluations (summary)
- https://imaginet.com/2023/case-study-delight-users-maximize-adoption-ux-design/ (summary)
