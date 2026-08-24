#!/usr/bin/env bash
# Build ready-to-paste Gemini prompts from docs/prompts/CODEMAP_generation.md.
#
#   bash docs/prompts/build_codemap_prompts.sh
#
# Writes one self-contained prompt per folder into output/codemap_prompts/.
# Paste each file's entire contents into Gemini as one message, in numbered
# order. output/ is gitignored, so these are regenerable scratch, not source.
set -euo pipefail

cd "$(dirname "$0")/../.."
OUT=output/codemap_prompts
COMMIT=$(git rev-parse --short HEAD)
rm -rf "$OUT" && mkdir -p "$OUT"

# Everything above "## The files" in Prompt A, with {{FOLDER}}/{{COMMIT}} filled.
header() {
  local folder="$1" extra="$2"
  cat <<EOF
You are documenting one folder of a Python repository so that AI coding agents
can navigate it without opening every file. You are NOT reviewing the code, NOT
suggesting improvements, and NOT summarizing what the project does overall.

## The project, for context only

"OAG Consumer Complaint Entity Cleaner" — a batch tool that takes a spreadsheet
of consumer-complaint entries (messy business names and addresses typed by the
public) and adds standardized-name/address suggestions plus a confidence flag.
It never overwrites the original entry; a human reviews every suggestion. The
core is an entity-resolution pipeline: alias expansion, fuzzy name matching,
address-based disambiguation, and two optional fallbacks (local embeddings, the
Foursquare Places API).

Do not restate any of the above in your output. It is background so you can tell
a pipeline stage from a build script.

## Your task

Folder: \`$folder\`
Repository state: commit $COMMIT

Below are the files in this folder. For EACH file, produce one table row
describing what that file is for.
$extra
## Hard rules

1. EVERY claim you write must be supported by text that appears in the file you
   were given. Module docstrings in this repo are detailed and authoritative —
   compress them. Do not infer purpose from a filename.
2. If a file has no docstring and its purpose is not clear from its code, write
   the Purpose cell as \`UNCLEAR — no docstring; defines <top-level names>\` and
   list the actual function/class names you see. Never guess. An honest UNCLEAR
   is more useful to the next agent than a confident wrong sentence.
3. Describe PURPOSE, not STATUS. Never write that something is new, recent,
   finished, in progress, deprecated, planned, or improved. This repository
   tracks status in ROADMAP.md and EVAL.md; a status claim here would be a
   second source of truth that goes stale. Write what the file is FOR, in the
   present tense, as if it had always existed.

   EXCEPTION: if a file's own JOB is to record status, scope, or history, say so
   plainly. "Records which work is planned" is a purpose; "this work is planned"
   is a status. The first is required, the second is banned. Do not let this rule
   push you into describing a tracking document by its formatting instead of by
   its authority.

3b. If a file declares its own authority over some question — that it is the
   single source of truth for something, that it supersedes another file, that
   another file defers to it — that declaration IS its purpose. Lead with it.
   An agent arriving cold needs to know which file wins a disagreement.
4. No dates, no version numbers, no commit references, no line-count or
   file-size claims, no performance timings.
5. Do not editorialize. No "cleanly", "robust", "elegant", "simply", "just".
6. One row per file. Do not merge files. Do not skip files.

## Length budget

- Purpose cell: one sentence, 25 words maximum.
- Gotcha cell: one clause, 20 words maximum, or \`—\` if there is none.
- Folder summary paragraph: 3 sentences maximum.

Stay inside these budgets. A long entry is a failed entry.

## What counts as a Gotcha

Fill the Gotcha column ONLY when the file itself states a constraint an agent
could violate by accident. Real examples of the kind of thing that qualifies:

- the file says its data is frozen or must not be edited by a build session
- the file says it is a one-shot migration and must not be re-run
- the file says its comments' numbers were measured against a stale input
- the file says it must be invoked a specific way to import correctly
- the file says its output is regenerable cache rather than source of truth
- the file names a decision that must not be reversed, or a deleted/superseded
  document that must not be revived

If the file does not say something like that, write \`—\`. Do not manufacture
gotchas. Most files will have none.

The Gotcha must not restate the Purpose. If the two cells would say the same
thing, the Purpose cell is where it belongs — say what the file DOES there, and
put only the trap in the Gotcha. Two cells carrying one fact wastes both.

Before you write \`—\` for a Gotcha, scan that file's text once more for the
words "do not", "never", "must not", "caution", "warning", "one-shot", "frozen",
or "stale". If any appear and describe something an agent could do wrong, that
is a Gotcha and \`—\` is the wrong answer.

If a file's docstring shows how to run it, and the command differs from plain
\`python <path>\`, put the exact command in the Gotcha cell verbatim.

## Output format

Output EXACTLY this and nothing else. No preamble, no closing remarks.

CRITICAL — wrap your ENTIRE output in a single fenced code block, opened with
four backticks and the word markdown, and closed with four backticks. Four, not
three, so that any backticks inside your content do not end the block early.
This output is going to be pasted into a .md file, so I need the raw markdown
source, not a rendered version of it.

Inside that block, the table MUST be a GitHub-flavored markdown pipe table:
ASCII pipes, hyphens, and colons only. Do NOT draw the table with box-drawing
characters. These characters are FORBIDDEN anywhere in your output:

    ─ │ ┼ ┌ ┐ └ ┘ ├ ┤ ┬ ┴ ━ ┃ ╋ █ ═ ║ ╬

Do not pad cells with spaces to align the columns. Ragged pipes are correct;
a visually aligned table is a sign you are formatting for display instead of
emitting source. One row per line, no wrapped cells.

Every line inside the fence must start at column zero. Do NOT indent the table,
the heading, or the summary paragraph. Four leading spaces turns a block into a
code block in markdown, which would break the table. The only lines that may
begin with whitespace are none — there are none.

WRONG (box characters, and indented):
>>>  File      │ Purpose
>>> ───────────┼──────────
>>>  app.py    │ Runs the reviewer.

RIGHT (pipes, flush against column zero — the >>> marks the left margin and is
NOT part of the output):
>>>| File | Purpose | Gotcha |
>>>|------|---------|--------|
>>>| \`app.py\` | Runs the reviewer. | — |

The em-dash \`—\` used as the empty-Gotcha marker is fine and expected; it is
not a box-drawing character.

### \`$folder\`

<Three sentences maximum: what this folder holds and when an agent would come
here. Do not list the files again — the table does that.>

| File | Purpose | Gotcha |
|------|---------|--------|
| \`name.py\` | One sentence, ≤25 words. | — |

## The files

EOF
}

emit() { echo "----- FILE: $1 -----"; }

# 01 repo root
{
  header "repo root (top level)" "
Note: four markdown files here (README, ROADMAP, EVAL, AUTOPSY) address
different audiences and defer to each other in a specific order. They state
those relationships in their own opening lines. Capture WHICH QUESTION each one
answers and which file overrides it — an agent that reads the wrong one of these
four gets a confidently wrong answer. Do not describe all four as documentation.
"
  for f in app.py README.md ROADMAP.md EVAL.md AUTOPSY_2026-07-26.md AGENTS.md .githooks/pre-commit .github/workflows/eval.yml requirements.txt .gitignore; do
    emit "$f"
    case "$f" in
      requirements.txt|.gitignore|.githooks/pre-commit|.github/workflows/eval.yml) cat "$f" ;;
      *) head -60 "$f" ;;
    esac
    echo
  done
} > "$OUT/01_root.txt"

# 02 src — whole files; this is the pipeline itself
{
  header "src/" ""
  for f in src/*.py; do emit "$f"; cat "$f"; echo; done
} > "$OUT/02_src.txt"

# 03 scripts
{
  header "scripts/" "
Note: these are entry points run by hand, not imported modules. Several state
their exact invocation in the docstring — capture it in the Gotcha cell.
"
  for f in scripts/*.py; do emit "$f"; head -60 "$f"; echo; done
} > "$OUT/03_scripts.txt"

# 04 tests — docstring plus the test names, which is where behavior lives
{
  header "tests/" "
Note: for a test file, Purpose means WHAT BEHAVIOR IS PROTECTED, phrased so an
agent knows what it would break. Do not write \"tests the X module\" — that is
already obvious from the filename and tells the reader nothing.
"
  for f in tests/*.py; do
    emit "$f"; head -20 "$f"
    echo "--- test function names in this file ---"
    grep -E '^(def|    def) test' "$f" || echo "(none)"
    echo
  done
} > "$OUT/04_tests.txt"

# 05 docs/tasks
{
  header "docs/tasks/" "
Note: each of these is an implementation brief for one unit of work. Purpose
means what change the brief specifies. Do NOT say whether it was carried out.
"
  for f in docs/tasks/*.md; do emit "$f"; head -40 "$f"; echo; done
} > "$OUT/05_docs_tasks.txt"

# 06 data/reference
{
  header "data/reference/" ""
  for f in data/reference/*; do
    emit "$f"
    case "$f" in *.md) cat "$f" ;; *) head -3 "$f" ;; esac
    echo
  done
} > "$OUT/06_data_reference.txt"

# 07 data/synthetic
{
  header "data/synthetic/" ""
  for f in data/synthetic/*; do
    emit "$f"
    case "$f" in *.md) cat "$f" ;; *) head -3 "$f" ;; esac
    echo
  done
} > "$OUT/07_data_synthetic.txt"

# 08 data/eval
{
  header "data/eval/" "
Note: these are the frozen label sets the evaluation harness scores against.
"
  for f in data/eval/*; do emit "$f"; head -3 "$f"; echo; done
} > "$OUT/08_data_eval.txt"

# 09 local-only artifacts — one combined section
{
  header "local-only artifacts (data/raw/, data/cache/, output/)" "
Note: all three of these folders are gitignored. They exist on a developer
machine but are not source. Say what each holds and where it comes from. Use
ONE table covering all three; prefix each File cell with its folder.
"
  for f in data/raw/* data/cache/* output/*; do
    [ -f "$f" ] || continue
    emit "$f"
    case "$f" in
      *.npy) echo "(binary numpy array)" ;;
      *.json) head -c 400 "$f"; echo ;;
      *) head -3 "$f" ;;
    esac
    echo
  done
} > "$OUT/09_local_only.txt"

# 10 .claude
{
  header ".claude/" ""
  for f in .claude/agents/*.md; do emit "$f"; cat "$f"; echo; done
} > "$OUT/10_claude.txt"

# 11 assembly pass — run last, after all ten replies are collected
cat > "$OUT/11_assembly.txt" <<EOF
You are assembling a navigation document from sections that were written
separately. Your job is ordering and framing only.

## Hard rules

1. Do NOT rewrite, reword, shorten, or "improve" any table row. Copy every row
   through byte-for-byte. You are a stitcher, not an editor.
2. Do not add files that are not already in a section.
3. Do not add a status, progress, or roadmap section.
4. If two sections contradict each other, keep both and add a line under the
   later one: \`> Conflicts with the entry above; verify before relying on it.\`

## Output format

Wrap your ENTIRE output in one fenced code block opened with four backticks and
the word markdown, closed with four backticks. I am pasting this into a .md
file, so I need raw markdown source, not a rendered version.

Every table must be a GitHub-flavored markdown pipe table — ASCII pipes and
hyphens only. These characters are FORBIDDEN anywhere in your output:

    ─ │ ┼ ┌ ┐ └ ┘ ├ ┤ ┬ ┴ ━ ┃ ╋ █ ═ ║ ╬

Do not pad cells to align columns. If a section below arrived drawn with box
characters, convert it to pipes, but change NOTHING about the wording.

## Document shape

# CODEMAP

One paragraph, 4 sentences maximum: what this repository is and the shortest
path through it for an agent that has just arrived. Name the two or three files
an agent should read first.

**This file describes purpose, not status.** Progress, open work, and measured
results live in \`ROADMAP.md\` and \`EVAL.md\`. If this file and one of those
disagree about whether something is done, this file is wrong by construction —
it does not track that.

**Verified against commit:** $COMMIT

## Orientation

A 6-row table mapping a question an agent might arrive with to the folder that
answers it. Derive the questions from the sections you were given. Format:

| If you need to… | Go to |
|---|---|
| change how names are matched | \`src/\` |

## Folder reference

Then every section you were given, in this order:
repo root, \`src/\`, \`scripts/\`, \`tests/\`, \`docs/tasks/\`, \`data/reference/\`,
\`data/synthetic/\`, \`data/eval/\`, local-only artifacts, \`.claude/\`.

## Maintenance

Close with exactly this, verbatim:

> Regenerate with \`docs/prompts/CODEMAP_generation.md\` when files are added or
> removed. Update the verified-against commit when you do. If an entry here is
> wrong, fix the entry — do not add a correction note beneath it.

## The sections

<<< PASTE ALL TEN REPLIES BELOW THIS LINE, IN ORDER 01 THROUGH 10 >>>
EOF

echo "Wrote to $OUT (commit $COMMIT):"
wc -l "$OUT"/*.txt
