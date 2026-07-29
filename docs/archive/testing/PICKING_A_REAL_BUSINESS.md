# Picking a Real Business (Anchoring a Row)

*When to read: right before writing rows. This is the step people botch.*

> **Authoring here, not running:** Step 3 below shows how a row is *verified by
> running the pipeline*. That's the ideal, and it's what the project side does
> with your file. On this authoring machine you don't run it — so treat Step 3
> as *how to reason about the expected outcome*, and set your label as a
> hypothesis you flag if unsure (`ADVERSARIAL_PLAYBOOK.md` → "How to reason out
> the expected outcome"). If you happen to have a Python environment and *can*
> run it, great — do; it only makes your labels stronger.

Every test starts from a **real row in the registry**, not from your
imagination. You build the messy input *around* a business that actually exists.

## Step 1 — Find a real business
Search the registry for something you want to test:
```
grep -i "compass coffee" data/reference/dc_businesses.csv | head
```
Copy its exact `entity_id`, `registered_name`, and address. Example row:
```
B13854,Compass Coffee,555 13TH ST,WASHINGTON,DC,20004
```

## Step 2 — Make the input messy
Now write what a sloppy complainant might type for *that* business:
- name: `compass coffee` / `Compas Coffee` / `the coffee spot on 13th`
- address: `555 13th St NW` / `13th St NW` / blank

## Step 3 — DON'T guess the outcome. Derive it.
Run the input through the real pipeline once and *look* at what it does:
```
PYTHONPATH=. .venv/bin/python -c "
import pandas as pd
from src.pipeline import process_complaints
ref = pd.read_csv('data/reference/dc_businesses.csv')
df = pd.DataFrame([{'complaint_id':1,'entered_business_name':'compass coffee','entered_address':'555 13th St NW'}])
out = process_complaints(df, ref)
print(out[['entity_id','suggested_name','confidence']].to_string())
"
```
- If the pipeline's behavior is **correct**, use it as your `expected_*` — now
  the row locks in good behavior against future regressions.
- If you believe the pipeline is **wrong**, you've found a real bug. Don't
  paper over it with a label that matches the buggy output — note it for the
  maintainer (see `CODEX_WORKFLOW.md` step 6).

## The golden rule
> An expected label you *ran and verified* is a test. An expected label you
> *guessed* is a coin flip that will waste the maintainer's time.

## Two facts that save you from dead ends
- **`entity_id`s are minted only when the registry is built**, never at runtime.
  So the pipeline can only ever return an id that already exists in
  `dc_businesses.csv`. If a real business isn't in the file (e.g. a shop
  licensed under a parent company's name), the correct expectation is
  `REVIEW`/`NO_MATCH`, not a made-up id.
- **Franchises share a name across many rows.** Searching `starbucks` returns
  many locations. With no distinguishing address, the honest expectation is
  usually `REVIEW` (a tie), not a specific location.
