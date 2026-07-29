# Codex Prompts (with Guardrails)

*When to read: when you want Codex to draft rows for you. Paste a prompt, then
**verify everything it returns** (`CODEX_WORKFLOW.md`, step 3).*

## ⚠️ Read this first
Codex will happily produce plausible-looking `entity_id`s and confidently wrong
`expected_outcome` labels. **Everything it emits is a draft to verify against
the real registry and the real grader — never truth.** The guardrails below make
its output easier to verify; they do not remove the need to verify.

---

## Prompt 1 — Generate candidate rows for one pattern
```
You are drafting rows for a labeled test CSV with columns:
complaint_id, entered_business_name, entered_address, expected_entity_id, expected_outcome, test_category

Rules you MUST follow:
1. Anchor every row to a REAL business I paste below — use its exact entity_id.
2. NEVER invent an entity_id. If unsure, leave it blank and expect NO_MATCH.
3. For REVIEW or NO_MATCH rows, leave expected_entity_id blank.
4. Do NOT assert expected_outcome as fact. For each row, give the input plus a
   one-line reason for the outcome you'd guess, so I can verify by running it.
5. Focus on this messiness pattern: <PASTE ONE PATTERN FROM PATTERN_CATALOG.md>

Real business to anchor to:
<PASTE A ROW FROM dc_businesses.csv, e.g. B13854,Compass Coffee,555 13TH ST,WASHINGTON,DC,20004>

Generate 8 candidate rows. Vary the messiness; don't repeat the same trick.
```

## Prompt 2 — Brainstorm hard cases for a business
```
Given this real DC business: <PASTE ROW>
List 10 different ways a confused or sloppy complainant might type its name
and/or address — typos, colloquialisms, wrong quadrant, missing info, landmark
references. For each, note whether you'd expect a confident match, an ambiguous
review, or no match — and WHY. Do not output entity_ids; I will fill those in
after verifying.
```

## Prompt 3 — Turn verified drafts into CSV rows
```
Here are inputs I've already verified against the pipeline, with their real
outcomes:
<PASTE: name | address | real entity_id | real outcome | category>
Format them as CSV rows matching:
complaint_id, entered_business_name, entered_address, expected_entity_id, expected_outcome, test_category
Use complaint_ids starting at <N>. Leave expected_entity_id blank for any
REVIEW/NO_MATCH row.
```

## After every Codex batch
1. Verify each row by running it (`CODEX_WORKFLOW.md` step 3).
2. Grade the scratch file.
3. Triage failures: *my label wrong, or code wrong?*
4. Only then fold into the real set.

If you catch Codex inventing an id or asserting an unverified label, that's
expected — the workflow assumes it. The verification step is what makes the
test set trustworthy.
