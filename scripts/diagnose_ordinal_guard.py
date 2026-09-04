"""What an exact-ordinal identity guard would cost, on today's code.

Companion to `scripts/diagnose_ordinal_collision.py`, which asks whether the
ordinal collision causes wrong resolutions (RESOLVE-6: it does not). This asks
the next question down -- what the candidate fix costs -- and adds the control
RESOLVE-6 did not run, because the population it needed did not exist yet:
what happens when the correct answer is ABSENT from the registry, which is the
residential-landlord case by construction (`build_reference_from_bbl.py` drops
36,999 Housing: Residential/Transient licences).

The guard under test wraps `address_consistency_check`: when the original says
the streets agree but both sides carry a well-formed ordinal and those ordinals
differ, return `street_name_mismatch`. This is RESOLVE-6's candidate fix,
applied by monkeypatch so `src/` is never modified.

**Diagnostic, not a scorer.** Reports pipeline behaviour on synthesised input,
compares against no label set, produces no score. Touches no file under
`data/eval/` or `data/synthetic/` except to read the frozen surfaces, imports
nothing from the scorers, and writes nothing.

Usage:
    PYTHONPATH=. .venv/bin/python -u scripts/diagnose_ordinal_guard.py [N] [SEED]
"""
import re
import sys

import pandas as pd
from rapidfuzz import fuzz

sys.path.insert(0, ".")
import src.pipeline as P
from src.clean_addresses import parse_address
from src.disambiguate import address_consistency_check as _orig, canonicalize_street_name

N_ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 20260823
ORDINAL_RE = re.compile(r"\b(\d+(?:ST|ND|RD|TH))\b", re.IGNORECASE)
CANONICAL_ORDINAL_RE = re.compile(r"^(\d+)(ST|ND|RD|TH)$")

TIER_A = [
    "data/synthetic/eval_dirty_cases_1.csv",
    "data/synthetic/eval_dirty_cases_2.csv",
    "data/synthetic/eval_dirty_cases_3.csv",
    "data/synthetic/adversarial_cases_codex_3_address_alternates.csv",
]
DECISION = ["entity_id", "confidence", "resolution_notes", "suggested_entity_id"]


def _ordinal_of(address):
    try:
        street = canonicalize_street_name(parse_address(address).get("StreetName", "") or "")
    except Exception:
        return None
    match = CANONICAL_ORDINAL_RE.match(street.upper().strip())
    return match.group(0) if match else None


def guarded(entered, ref, suffix_index):
    verdict = _orig(entered, ref, suffix_index)
    if verdict == "street_name_mismatch":
        return verdict
    entered_ord, ref_ord = _ordinal_of(entered), _ordinal_of(ref)
    if entered_ord and ref_ord and entered_ord != ref_ord:
        return "street_name_mismatch"
    return verdict


def run(inp, reference, fn):
    P.address_consistency_check = fn
    try:
        return P.process_complaints(inp, reference).reset_index(drop=True)
    finally:
        P.address_consistency_check = _orig


def eid(frame, i):
    value = frame.at[i, "entity_id"]
    return "" if pd.isna(value) else str(value).strip()


ref = pd.read_csv("data/reference/dc_businesses.csv")

# --- 1. the governed eval surfaces -----------------------------------------
print("=" * 72)
print("1. Tier A and Tier B under the guard")
print("=" * 72)
for path in TIER_A:
    labels = pd.read_csv(path, keep_default_na=False)
    inp = labels[["entered_business_name", "entered_address"]].copy()
    ids = labels["complaint_id"].astype(str).tolist()
    base, new = run(inp, ref, _orig), run(inp, ref, guarded)
    moved = [
        (ids[i], {c: base.at[i, c] for c in DECISION}, {c: new.at[i, c] for c in DECISION})
        for i in range(len(base))
        if any(str(base.at[i, c]) != str(new.at[i, c]) for c in DECISION)
    ]
    print(f"  {path.split('/')[-1]:52s} rows={len(labels):4d} moved={len(moved)}")
    for cid, b, n in moved:
        print(f"      {cid}: {b['entity_id']!r}/{b['confidence']} -> {n['entity_id']!r}/{n['confidence']}"
              f"   note {b['resolution_notes']!r} -> {n['resolution_notes']!r}")

labels = pd.read_csv("data/eval/cluster_labels_v1.csv", dtype={"row_id": "string"}, keep_default_na=False)
inp = labels[["entered_name", "entered_address"]].rename(columns={"entered_name": "entered_business_name"})
base, new = run(inp, ref, _orig), run(inp, ref, guarded)
moved = sum(
    1 for i in range(len(base)) if any(str(base.at[i, c]) != str(new.at[i, c]) for c in DECISION)
)
print(f"  {'cluster_labels_v1.csv (Tier B)':52s} rows={len(labels):4d} moved={moved}")

# --- the colliding-ordinal population --------------------------------------
vocab = {
    m.group(1).upper()
    for r in ref.itertuples(index=False)
    if (m := ORDINAL_RE.search(str(r.address_line1) or ""))
}
colliders = {a: sorted(b for b in vocab if b != a and fuzz.ratio(a, b) >= 85) for a in vocab}
colliders = {a: v for a, v in colliders.items() if v}
rows = [
    r for r in ref.itertuples(index=False)
    if (m := ORDINAL_RE.search(str(r.address_line1) or "")) and m.group(1).upper() in colliders
]
sample = pd.Series(range(len(rows))).sample(n=min(N_ROWS, len(rows)), random_state=SEED).tolist()

swapped, verbatim, true_ids = [], [], []
for i in sample:
    r = rows[i]
    addr = str(r.address_line1)
    m = ORDINAL_RE.search(addr)
    ordinal = m.group(1).upper()
    swapped.append({"entered_business_name": r.registered_name,
                    "entered_address": addr[:m.start(1)] + colliders[ordinal][0] + addr[m.end(1):]})
    verbatim.append({"entered_business_name": r.registered_name, "entered_address": addr})
    true_ids.append(r.entity_id)
swapped, verbatim = pd.DataFrame(swapped), pd.DataFrame(verbatim)
n = len(swapped)

# --- 2. cost: the correct answer IS present --------------------------------
print("\n" + "=" * 72)
print(f"2. Cost -- ordinal swapped, correct answer present ({n} rows, seed {SEED})")
print("=" * 72)
for tag, fn in (("shipped", _orig), ("+ ordinal guard", guarded)):
    out = run(swapped, ref, fn)
    same = sum(1 for i in range(n) if eid(out, i) == true_ids[i])
    held = sum(1 for i in range(n) if not eid(out, i))
    print(f"  {tag:18s} correct {same:4d} ({same/n:5.1%})   held {held:4d} ({held/n:5.1%})"
          f"   wrong {n-same-held:3d} ({(n-same-held)/n:5.1%})")

# --- 3. the landlord shape: the correct answer is ABSENT -------------------
ref_absent = ref[~ref["entity_id"].isin(set(true_ids))].copy()
print("\n" + "=" * 72)
print(f"3. Landlord shape -- correct answer absent (registry {len(ref)} -> {len(ref_absent)})")
print("=" * 72)
for tag, fn in (("shipped", _orig), ("+ ordinal guard", guarded)):
    out = run(swapped, ref_absent, fn)
    wrong = sum(1 for i in range(n) if eid(out, i))
    print(f"  {tag:18s} asserted a WRONG entity {wrong:4d} ({wrong/n:5.1%})")

# --- 4. the control RESOLVE-6 did not run ----------------------------------
out = run(verbatim, ref_absent, _orig)
wrong = sum(1 for i in range(n) if eid(out, i))
print(f"  {'CONTROL':18s} address verbatim, answer absent, shipped:"
      f" WRONG {wrong:4d} ({wrong/n:5.1%})")
print("\n  If the control matches or exceeds the swapped rate, the collision")
print("  contributes no excess wrong assertions and the guard's apparent gain")
print("  is generic suppression, not a fix.")
