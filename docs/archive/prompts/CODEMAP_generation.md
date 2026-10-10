# Prompt: generate `docs/CODEMAP.md`

Serves: agent navigation of this repository.
Target model: Gemini Flash (any recent version). Written for a fast, cheap model,
so it trades cleverness for explicit constraints and small batches.

Run **Prompt A** once per folder listed in the inventory. Collect the outputs.
Then run **Prompt B** once over the collected outputs to stitch the file together.

Why split: a Flash-class model asked to hold 15,894 lines of Python and produce a
correct 8-section document in one pass will invent purposes for files it did not
actually read. One folder per call keeps every claim traceable to text in front
of it.

---

## Prompt A — per-folder pass

Send this once per folder. Substitute `{{FOLDER}}`, `{{COMMIT}}`, and `{{FILES}}`.

````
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

Folder: `{{FOLDER}}`
Repository state: commit {{COMMIT}}

Below are the files in this folder. For EACH file, produce one table row
describing what that file is for.

## Hard rules

1. EVERY claim you write must be supported by text that appears in the file you
   were given. Module docstrings in this repo are detailed and authoritative —
   compress them. Do not infer purpose from a filename.
2. If a file has no docstring and its purpose is not clear from its code, write
   the Purpose cell as `UNCLEAR — no docstring; defines <top-level names>` and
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
7. Skip nothing for being obvious, but DO skip: `__pycache__`, `.pyc`, `.DS_Store`,
   and any file whose name starts with a dot, unless it was given to you.

## Length budget

- Purpose cell: one sentence, 25 words maximum.
- Gotcha cell: one clause, 20 words maximum, or `—` if there is none.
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

If the file does not say something like that, write `—`. Do not manufacture
gotchas. Most files will have none.

The Gotcha must not restate the Purpose. If the two cells would say the same
thing, the Purpose cell is where it belongs — say what the file DOES there, and
put only the trap in the Gotcha. Two cells carrying one fact wastes both.

Before you write `—` for a Gotcha, scan that file's text once more for the
words "do not", "never", "must not", "caution", "warning", "one-shot", "frozen",
or "stale". If any appear and describe something an agent could do wrong, that
is a Gotcha and `—` is the wrong answer.

## Invocation convention

If a file's docstring shows how to run it, and the command differs from plain
`python <path>`, put the exact command in the Gotcha cell verbatim.

## Output format

Output EXACTLY this and nothing else. No preamble, no closing remarks.

CRITICAL — wrap your ENTIRE output in a single fenced code block, opened with
four backticks and the word markdown, and closed with four backticks. Four, not
three, so backticks inside your content do not end the block early. This output
is going into a .md file, so I need raw markdown source, not a rendered version.

Inside that block the table MUST be a GitHub-flavored markdown pipe table:
ASCII pipes, hyphens, and colons only. Do NOT draw the table with box-drawing
characters. These are FORBIDDEN anywhere in your output:

    ─ │ ┼ ┌ ┐ └ ┘ ├ ┤ ┬ ┴ ━ ┃ ╋ █ ═ ║ ╬

Do not pad cells with spaces to align the columns. Ragged pipes are correct; a
visually aligned table means you are formatting for display instead of emitting
source. One row per line, no wrapped cells. The em-dash `—` used as the empty-
Gotcha marker is fine and expected; it is not a box-drawing character.

Every line inside the fence must start at column zero. Do NOT indent the table,
the heading, or the summary paragraph — four leading spaces turns a block into a
markdown code block and breaks the table. Note that any example table shown in
this prompt must therefore be marked with a left-margin sentinel rather than
indented, or the model copies the indentation into its answer.

### `{{FOLDER}}`

<Three sentences maximum: what this folder holds and when an agent would come
here. Do not list the files again — the table does that.>

| File | Purpose | Gotcha |
|------|---------|--------|
| `name.py` | One sentence, ≤25 words. | — |

## The files

{{FILES}}
````

### How to supply `{{FILES}}`

Concatenate the folder's files with a clear delimiter. For code folders, the
first 60 lines of each file is enough — that captures the module docstring and
imports, which is where the purpose lives. For `src/` send whole files if the
budget allows.

```bash
# from the repo root
FOLDER=src
for f in "$FOLDER"/*.py; do
  echo "----- FILE: $f -----"
  head -60 "$f"
done
```

For data folders (`data/*`, `output/`), send the header row and two sample rows
of each CSV instead, plus any `.md` file in full:

```bash
FOLDER=data/eval
for f in "$FOLDER"/*; do
  echo "----- FILE: $f -----"
  case "$f" in
    *.md) cat "$f" ;;
    *.csv) head -3 "$f" ;;
    *) echo "(binary or non-text)" ;;
  esac
done
```

### Folder inventory — run Prompt A once per row

| Folder | Notes to include in the prompt |
|--------|--------------------------------|
| repo root | `app.py`, `README.md`, `ROADMAP.md`, `EVAL.md`, `AUTOPSY_2026-07-26.md`, `AGENTS.md`, `.githooks/pre-commit`, `.github/workflows/eval.yml`, `requirements.txt`, `.gitignore` |
| `src/` | the pipeline itself; send whole files if budget allows |
| `scripts/` | one-off and repeatable build/eval/diagnostic entry points |
| `tests/` | for these, Purpose = what behavior is protected, not "tests X" |
| `docs/tasks/` | implementation briefs; send each file's first 40 lines |
| `data/reference/` | includes `SOURCE.md` — send it in full |
| `data/synthetic/` | includes `EVAL_CSV_SPEC.md` and a notes file — send those in full |
| `data/eval/` | frozen label sets |
| `data/raw/`, `data/cache/`, `output/` | gitignored; document as local-only artifacts |
| `.claude/` | agent definitions |

`docs/archive/` no longer exists; its contents live only in git history
(`git show 3c9dbb3^:docs/archive/HANDOFF.md`). Do not run a pass on it, and do
not recreate it.

---

## Prompt B — assembly pass

Send this once, with every Prompt A output concatenated in place of `{{SECTIONS}}`.

> The ready-to-paste version of this, with the commit filled in and the same
> four-backtick fence and box-drawing-character rules as Prompt A, is generated
> as `output/codemap_prompts/11_assembly.txt`. Prefer that over the copy below,
> which is kept here only so this document reads end to end.

````
You are assembling a navigation document from sections that were written
separately. Your job is ordering and framing only.

## Hard rules

1. Do NOT rewrite, reword, shorten, or "improve" any table row. Copy every row
   through byte-for-byte. You are a stitcher, not an editor.
2. Do not add files that are not already in a section.
3. Do not add a status, progress, or roadmap section.
4. If two sections contradict each other, keep both and add a line under the
   later one: `> Conflicts with the entry above; verify before relying on it.`

## Output

Produce a single markdown document with exactly this shape:

# CODEMAP

One paragraph, 4 sentences maximum: what this repository is and the shortest
path through it for an agent that has just arrived. Name the two or three files
an agent should read first.

**This file describes purpose, not status.** Progress, open work, and measured
results live in `ROADMAP.md` and `EVAL.md`. If this file and one of those
disagree about whether something is done, this file is wrong by construction —
it does not track that.

**Verified against commit:** {{COMMIT}}

## Orientation

A 6-row table mapping a question an agent might arrive with to the folder that
answers it. Derive the questions from the sections you were given. Format:

| If you need to… | Go to |
|---|---|
| change how names are matched | `src/` |

## Folder reference

Then every section you were given, in this order:
repo root, `src/`, `scripts/`, `tests/`, `docs/tasks/`, `data/reference/`,
`data/synthetic/`, `data/eval/`, local-only artifacts (`data/raw/`,
`data/cache/`, `output/` combined under one heading), `.claude/`.

## Maintenance

Close with exactly this, verbatim:

> Regenerate with `docs/prompts/CODEMAP_generation.md` when files are added or
> removed. Update the verified-against commit when you do. If an entry here is
> wrong, fix the entry — do not add a correction note beneath it.

## The sections

{{SECTIONS}}
````

---

## Acceptance check

Before committing the generated `docs/CODEMAP.md`, verify:

1. **Coverage.** Every tracked file appears exactly once.
   ```bash
   git ls-files | grep -v '^docs/CODEMAP.md$' | while read -r f; do
     grep -q "$(basename "$f")" docs/CODEMAP.md || echo "MISSING: $f"
   done
   ```
2. **No invented files.** Every backticked filename in the map exists on disk,
   with one deliberate exception: the local-only section (`data/raw/`,
   `data/cache/`, `output/`) documents artifacts by the script that produces
   them, so its entries are expected to be absent on a clean checkout or after
   an `output/` sweep. Do not delete those rows to make this check pass.
3. **No status language.** This should return nothing:
   ```bash
   grep -niE '\b(new|recently|now|currently|deprecated|planned|TODO|improved|fixed|WIP)\b' docs/CODEMAP.md
   ```
4. **No box-drawing characters.** A rendering CLI will hand back a prettified
   table that is not valid markdown source. This should return nothing:
   ```bash
   grep -n '[─│┼┌┐└┘├┤┬┴━┃╋█═║╬]' docs/CODEMAP.md
   ```
   If it fires, the fix is not to hand-convert the table — re-request the batch
   asking for the four-backtick fenced block, since a renderer that mangled the
   table has probably also dropped or reflowed cell contents.
5. **Spot-check three entries** against the files' actual docstrings. If any one
   of the three is wrong, regenerate that folder rather than patching the line —
   a wrong entry usually means the folder's batch was too large.
