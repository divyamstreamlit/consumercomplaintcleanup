"""Does an ordinal-street collision cause wrong resolutions, or absorb typos?

Every ordinal street name the DC registry uses collides with at least one other
at fuzz.ratio == 85.7 -- one point over _STREET_NAME_MATCH_THRESHOLD -- because
dropping a leading digit from a 3-4 character token barely moves the ratio
("5TH"/"25TH", "4TH"/"14TH"). This asks what that actually costs.

Method, same shape as diagnose_quadrant_flip.py: take registry rows on a
colliding ordinal street, swap the ordinal for one that collides with it, feed
the EXACT registered name back, and see what the pipeline asserts.

**This is a diagnostic, not a scorer.** It reports what the pipeline does on
synthesised input; it compares against no label set and produces no score. It
touches no file under data/eval/ or data/synthetic/, imports nothing from the
scorers, and writes nothing. Read-only.

Usage:
    PYTHONPATH=. .venv/bin/python -u scripts/diagnose_ordinal_collision.py [N] [SEED]
"""
import re
import sys

import pandas as pd
from rapidfuzz import fuzz

sys.path.insert(0, ".")
from src.pipeline import process_complaints

N_ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 20260823
ORDINAL_RE = re.compile(r"\b(\d+(?:ST|ND|RD|TH))\b", re.IGNORECASE)

ref = pd.read_csv("data/reference/dc_businesses.csv")
by_id = {r.entity_id: r for r in ref.itertuples(index=False)}

vocab = set()
for r in ref.itertuples(index=False):
    m = ORDINAL_RE.search(str(r.address_line1) or "")
    if m:
        vocab.add(m.group(1).upper())
colliders = {a: sorted(b for b in vocab if b != a and fuzz.ratio(a, b) >= 85) for a in vocab}
colliders = {a: v for a, v in colliders.items() if v}
print(f"ordinal streets in registry: {len(vocab)}   with a collider: {len(colliders)}")
print(f"colliding pairs: {sum(len(v) for v in colliders.values()) // 2}")

rows = [r for r in ref.itertuples(index=False)
        if (m := ORDINAL_RE.search(str(r.address_line1) or "")) and m.group(1).upper() in colliders]
print(f"registry rows on a colliding ordinal street: {len(rows)}")

samp = pd.Series(range(len(rows))).sample(n=min(N_ROWS, len(rows)), random_state=SEED).tolist()
cases = []
for i in samp:
    r = rows[i]
    addr = str(r.address_line1)
    m = ORDINAL_RE.search(addr)
    o = m.group(1).upper()
    cases.append((r.entity_id, r.registered_name,
                  addr[:m.start(1)] + colliders[o][0] + addr[m.end(1):]))
print(f"cases built (seed {SEED}): {len(cases)}\n")

inp = pd.DataFrame([{"entered_business_name": n, "entered_address": s} for _, n, s in cases])
out = process_complaints(inp, ref)

held = same = 0
different = []
for (true_id, name, swapped), (_, row) in zip(cases, out.iterrows()):
    got = row.get("entity_id")
    got = "" if pd.isna(got) else str(got).strip()
    if not got:
        held += 1
    elif got == true_id:
        same += 1
    else:
        different.append((name, swapped, by_id[got].registered_name,
                          by_id[got].address_line1, row.get("confidence")))

n = len(cases)
print(f"{'returned the SAME (correct) entity anyway':44s} {same:4d} {100*same/n:5.1f}%")
print(f"{'held at REVIEW / no id':44s} {held:4d} {100*held/n:5.1f}%")
print(f"{'asserted a DIFFERENT entity':44s} {len(different):4d} {100*len(different)/n:5.1f}%")
if different:
    print("\nthe different-entity assertions:")
    for name, swapped, got_name, got_addr, conf in different:
        print(f"  {str(name)[:30]:31s} @ {swapped[:26]:27s}")
        print(f"      -> {str(got_name)[:30]:31s} @ {str(got_addr)[:26]:27s} {conf}")
