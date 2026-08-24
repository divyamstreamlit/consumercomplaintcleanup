"""How often does a wrong quadrant make a *different* business win?

Takes registry rows whose address carries a quadrant, flips the quadrant
(N<->S, keeping E/W), feeds the **exact registered name** back in, and asks what
the pipeline does. The correct answer is always REVIEW: the entered address now
names a location the business is not at, and nothing else in the row is wrong.
Anything that asserts an entity_id is asserting a business the input did not
describe -- and MEDIUM still writes an entity_id.

Rebuilt 2026-08-24 from TASK_RESOLVE5_wrong_quadrant_house_number.md, which
recorded the original job-scoped probe's population (300 rows, seed 20260823,
drawn from the 13,977 registry rows carrying a quadrant) but not its flip rule.
The rule below is N<->S; treat the *class* of failure as the finding, not an
exact match to the brief's 7/300.

**This is a diagnostic, not a scorer.** It reports what the pipeline does on
synthesised input; it does not compare against a label set and it produces no
score. It touches no file under data/eval/ or data/synthetic/, imports nothing
from scripts/eval_against_labels.py or scripts/score_clusters.py, and writes
nothing. Read-only, like scripts/diagnose_merge_evidence.py.

Usage:
    PYTHONPATH=. .venv/bin/python -u scripts/diagnose_quadrant_flip.py [N] [SEED]
"""
import re
import sys

import pandas as pd

sys.path.insert(0, ".")
from src.pipeline import process_complaints

N_ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 20260823

FLIP = {"NW": "SW", "SW": "NW", "NE": "SE", "SE": "NE"}
QUADRANT_RE = re.compile(r"\b(NW|NE|SW|SE)\b\s*$", re.IGNORECASE)


def flip_quadrant(address: str):
    m = QUADRANT_RE.search(address or "")
    if not m:
        return None
    return address[: m.start(1)] + FLIP[m.group(1).upper()] + address[m.end(1):]


ref = pd.read_csv("data/reference/dc_businesses.csv")
by_id = {r.entity_id: r for r in ref.itertuples(index=False)}

with_quadrant = [r for r in ref.itertuples(index=False)
                 if QUADRANT_RE.search(str(r.address_line1) or "")]
print(f"registry rows carrying a quadrant: {len(with_quadrant)}")

sample = pd.Series(range(len(with_quadrant))).sample(
    n=min(N_ROWS, len(with_quadrant)), random_state=SEED
).tolist()
cases = []
for i in sample:
    r = with_quadrant[i]
    flipped = flip_quadrant(str(r.address_line1))
    if flipped:
        cases.append((r.entity_id, r.registered_name, str(r.address_line1), flipped))
print(f"cases built (seed {SEED}): {len(cases)}\n")

inp = pd.DataFrame([{"entered_business_name": n, "entered_address": f} for _, n, _, f in cases])
out = process_complaints(inp, ref)

held, same, different = 0, 0, []
for (true_id, name, true_addr, flipped), (_, row) in zip(cases, out.iterrows()):
    got = row.get("entity_id")
    got = "" if pd.isna(got) else str(got).strip()
    if not got:
        held += 1
    elif got == true_id:
        same += 1
    else:
        different.append((name, flipped, got, by_id[got].registered_name,
                          by_id[got].address_line1, row.get("confidence")))

total = len(cases)
print(f"{'held at REVIEW / no id (correct)':44s} {held:4d}  {100*held/total:5.1f}%")
print(f"{'returned the SAME entity anyway':44s} {same:4d}  {100*same/total:5.1f}%")
print(f"{'asserted a DIFFERENT entity':44s} {len(different):4d}  {100*len(different)/total:5.1f}%")
print()
if different:
    print("the different-entity assertions:")
    for name, flipped, got, got_name, got_addr, conf in different:
        print(f"  {str(name)[:30]:31s} @ {flipped[:26]:27s}")
        print(f"      -> {got}  {str(got_name)[:30]:31s} @ {str(got_addr)[:26]:27s} {conf}")
