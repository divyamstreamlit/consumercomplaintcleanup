"""Report the distribution of evidence behind every Stage 0a merge.

Serves docs/tasks/TASK_INSTR1_merge_evidence.md. This is a **diagnostic, not a
scorer**: it imports nothing from the Tier A / Tier B scoring path and computes
no metric that belongs in the scoreboard. Tier A stays with
scripts/eval_against_labels.py; Tier B stays with scripts/score_clusters.py.

The question it exists to answer: *if ambiguous merges were demoted to
human-reviewed suggestions instead of applied, how many merges would that
affect?* If the answer is small, a three-valued merge policy is nearly free. If
it is large, the review queue swallows the saving and the policy needs
rethinking.

Stage 0a merges at two sites, and only one of them is a decision:

  stem_collapse        two normalized names produce the same stem and become
                       one key in stem_counts. No score, no threshold. The
                       merge is a side effect of dictionary construction.
  candidate_admission  two DIFFERENT stems joined by score in the candidate
                       loop.

Nothing here proposes a threshold. `margin <= 4.0` appears in the headline as a
reporting convenience -- it is the smallest band containing the two remaining
known must-split pairs -- and must not be read as a proposed cutoff.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py \
        --input data/eval/cluster_labels_v1.csv
    PYTHONPATH=. .venv/bin/python scripts/diagnose_merge_evidence.py \
        --input data/synthetic/sample_complaints.csv

Writes output/merge_evidence_<input-stem>.csv. output/ is regenerable scratch:
the CSV is an artifact, and the numbers that matter go into EVAL.md.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

from src.clustering import classify_dropped_token, cluster_records

MARGIN_REPORTING_BAND = 4.0

_COLUMNS = [
    "site", "stem", "contributing_names", "dropped_tokens", "dropped_classes",
    "record_count", "seed_stem", "cand_stem", "brand_id", "ratio", "token_sort",
    "compact_sim", "wratio", "max_score", "margin", "shared_distinctive",
    "precondition_via", "carried_by", "containment_only", "address_relation",
    "seed_record_count", "cand_record_count",
]


def load_records(path: Path) -> list[dict]:
    """Read a complaint-shaped CSV into the record shape cluster_records takes.

    data/eval/cluster_labels_v1.csv is keyed row_id/entered_name; the synthetic
    files are keyed complaint_id/entered_business_name. Both are accepted so the
    same diagnostic runs over both, per the brief's Step 5.

    The input row is carried through underneath the normalized keys, so a
    true_brand_id column survives onto the processed records for --labels.
    cluster_records copies unknown keys forward (`{**rec, ...}`) and reads none
    of them.
    """
    rows = list(csv.DictReader(path.open()))
    records = []
    for idx, row in enumerate(rows):
        rid = row.get("row_id") or row.get("complaint_id") or str(idx)
        name = row.get("entered_name") or row.get("entered_business_name") or ""
        records.append({
            **row,
            "row_id": str(rid),
            "entered_name": str(name or ""),
            "entered_address": str(row.get("entered_address", "") or ""),
        })
    return records


def write_csv(merge_log: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=_COLUMNS)
        w.writeheader()
        for rec in merge_log:
            flat = {}
            for k in _COLUMNS:
                v = rec.get(k, "")
                flat[k] = "|".join(v) if isinstance(v, list) else v
            w.writerow(flat)


def _pct(n: int, total: int) -> str:
    return f"{100.0 * n / total:.2f}%" if total else "n/a"


def _counter_block(title: str, counts: Counter, total: int, indent: str = "  ") -> None:
    print(f"{indent}{title}")
    if not counts:
        print(f"{indent}  (none)")
        return
    for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        label = key if key != "" else "(none)"
        print(f"{indent}  {label:<40} {n:>6}  {_pct(n, total):>8}")


def report_site_1(records: list[dict]) -> None:
    total = len(records)
    print(f"\n=== Site 1 — stem collapse ({total} collapsed stems) ===")
    if not total:
        return
    absorbed = sum(len(r["contributing_names"]) for r in records)
    rows = sum(r["record_count"] for r in records)
    print(f"  distinct normalized names absorbed   {absorbed:>6}")
    print(f"  complaint rows under a collapsed stem{rows:>6}")

    # A stem may collapse on several classes at once, so these count stems, not
    # tokens, and the columns do not sum to the total.
    by_class = Counter(c for r in records for c in r["dropped_classes"])
    _counter_block("stems touching each dropped-token class:", by_class, total)
    _counter_block(
        "exact class combinations:",
        Counter("+".join(r["dropped_classes"]) or "(nothing dropped)" for r in records),
        total,
    )

    structure = [r for r in records if "structure_marker" in r["dropped_classes"]]
    print(f"\n  structure_marker (the wrong-merge-suspect bucket): "
          f"{len(structure)} / {total} = {_pct(len(structure), total)}")
    # Only the structure_marker tokens themselves. A stem in this bucket
    # usually dropped a legal-form token too ("ACME HOLDINGS LLC"), and listing
    # those here would put LLC at the top of a table about parent/operating
    # conflation.
    top = Counter(
        t for r in structure for t in r["dropped_tokens"]
        if classify_dropped_token(t) == "structure_marker"
    )
    _counter_block("structure_marker tokens dropped:", top, sum(top.values()))


def report_site_2(records: list[dict], wratio_floor: float) -> None:
    total = len(records)
    print(f"\n=== Site 2 — candidate admission ({total} admitted merges) ===")
    if not total:
        return
    print(f"  distinct stems absorbed              {len({r['cand_stem'] for r in records}):>6}")
    print(f"  distinct brand clusters receiving    {len({r['brand_id'] for r in records}):>6}")

    containment = [r for r in records if r["containment_only"]]
    print(f"\n  containment_only (WRatio alone carried it): "
          f"{len(containment)} / {total} = {_pct(len(containment), total)}")

    print("\n  margin above the floor (max_score - "
          f"{wratio_floor}), 1-point buckets:")
    buckets = Counter()
    for r in records:
        # margin is >= 0 by construction (max_score cleared the floor). Bucket
        # 15 is the tail, not a 1-point bucket.
        buckets[min(int(r["margin"]), 15)] += 1
    for b in range(16):
        n = buckets.get(b, 0)
        label = f"[{b}, {b + 1})" if b < 15 else "[15, +)"
        bar = "#" * min(60, round(60 * n / total))
        print(f"    {label:<10} {n:>6}  {_pct(n, total):>8}  {bar}")

    print()
    _counter_block("address_relation:", Counter(r["address_relation"] for r in records), total)
    _counter_block("precondition_via:", Counter(r["precondition_via"] for r in records), total)
    _counter_block("carried_by:", Counter("+".join(r["carried_by"]) for r in records), total)


def report_headline(site1: list[dict], site2: list[dict]) -> None:
    print("\n=== Headline — the ambiguous band ===")

    if site2:
        total = len(site2)
        c = {r_i for r_i, r in enumerate(site2) if r["containment_only"]}
        m = {r_i for r_i, r in enumerate(site2) if r["margin"] <= MARGIN_REPORTING_BAND}
        a = {r_i for r_i, r in enumerate(site2) if r["address_relation"] == "conflict"}
        band = c | m | a
        print(f"  Site 2 merges in the band: {len(band)} / {total} = {_pct(len(band), total)}")
        print(f"    containment_only                   {len(c):>6}  {_pct(len(c), total):>8}")
        print(f"    margin <= {MARGIN_REPORTING_BAND}                       {len(m):>6}  {_pct(len(m), total):>8}")
        print(f"    address_relation == conflict       {len(a):>6}  {_pct(len(a), total):>8}")
        # The three conditions are NOT disjoint. A naive sum overstates the band,
        # so the overlaps are reported rather than left to be inferred.
        print(f"    naive sum (overstates)             {len(c) + len(m) + len(a):>6}")
        print(f"    overlap containment & margin       {len(c & m):>6}")
        print(f"    overlap containment & conflict     {len(c & a):>6}")
        print(f"    overlap margin & conflict          {len(m & a):>6}")
        print(f"    all three                          {len(c & m & a):>6}")
    else:
        print("  Site 2: no admitted merges")

    if site1:
        total = len(site1)
        s = [r for r in site1 if "structure_marker" in r["dropped_classes"]]
        print(f"\n  Site 1 collapses touching a structure_marker: "
              f"{len(s)} / {total} = {_pct(len(s), total)}")
    else:
        print("\n  Site 1: no collapsed stems")

    print("\n  Counts alone cannot say whether these conditions catch the merges")
    print("  that are actually WRONG. Pass --labels for that; see report_against_truth.")


VETOES = {
    "margin": lambda m: m["margin"] <= MARGIN_REPORTING_BAND,
    "containment": lambda m: m["containment_only"],
    "conflict": lambda m: m["address_relation"] == "conflict",
    "band": lambda m: (m["containment_only"] or m["margin"] <= MARGIN_REPORTING_BAND
                       or m["address_relation"] == "conflict"),
}


def report_against_truth(site1: list[dict], site2: list[dict], results: list[dict]) -> None:
    """Do the flagged merges correspond to the merges that are actually wrong?

    The band's *size* says what a review queue would cost. It says nothing about
    what the queue would BUY, and the two can point opposite ways: a condition
    covering 70% of merges is worthless as a veto if the wrong merges are in the
    other 30%. This is the join that answers it.

    Event-level definitions, deliberately NOT the Tier B pairwise metric (which
    stays in scripts/score_clusters.py and is the number of record):

      stem truth set  the true_brand_ids of the records under that stem
      site 2 WRONG    seed's and cand's truth sets are disjoint -- the merge
                      created only cross-brand pairs
      site 1 WRONG    the collapsed stem's records span >= 2 true brands

    Event-level and pairwise rates are not comparable, and the gap between them
    is itself informative: wrong merges tend to join small stems (few pairs)
    while correct merges join large brand clusters (many pairs), so a high
    event-level wrong share can coexist with a low pairwise rate.
    """
    truth: dict[str, set] = {}
    for r in results:
        truth.setdefault(r["stem_name"], set()).add(r["true_brand_id"])

    print("\n=== Against the labels — do the conditions catch the WRONG merges? ===")

    wrong2 = [m for m in site2 if not (truth[m["seed_stem"]] & truth[m["cand_stem"]])]
    right2 = [m for m in site2 if truth[m["seed_stem"]] & truth[m["cand_stem"]]]
    print(f"\n  Site 2: {len(site2)} admissions = {len(wrong2)} wrong + {len(right2)} correct")

    if wrong2:
        print(f"\n  {'condition':<18} {'recall on wrong':>18} {'cost on correct':>18} {'precision':>10}")
        for name, fn in VETOES.items():
            w = sum(1 for m in wrong2 if fn(m))
            r = sum(1 for m in right2 if fn(m))
            prec = _pct(w, w + r)
            print(f"  {name:<18} {w:>5}/{len(wrong2):<4} {_pct(w, len(wrong2)):>8} "
                  f"{r:>5}/{len(right2):<4} {_pct(r, len(right2)):>8} {prec:>10}")

        missed = [m for m in wrong2 if not VETOES["band"](m)]
        print(f"\n  Wrong merges no condition reaches ({len(missed)}):")
        for m in missed:
            print(f"    {m['seed_stem']!r} + {m['cand_stem']!r}  margin={m['margin']:.2f} "
                  f"carried_by={'+'.join(m['carried_by'])} addr={m['address_relation']}")

    wrong1 = [m for m in site1 if len(truth[m["stem"]]) >= 2]
    print(f"\n  Site 1: {len(site1)} collapses = {len(wrong1)} wrong + "
          f"{len(site1) - len(wrong1)} correct")
    if site1:
        sm_w = sum(1 for m in wrong1 if "structure_marker" in m["dropped_classes"])
        sm_all = sum(1 for m in site1 if "structure_marker" in m["dropped_classes"])
        print(f"  structure_marker    {sm_w:>5}/{len(wrong1):<4} {_pct(sm_w, len(wrong1)):>8} "
              f"{sm_all - sm_w:>5}/{len(site1) - len(wrong1):<4} "
              f"{_pct(sm_all - sm_w, len(site1) - len(wrong1)):>8} {_pct(sm_w, sm_all):>10}")


def emit_counterfactual(results: list[dict], site2: list[dict], veto: str, out: Path) -> None:
    """Write the clusters CSV a given veto would have produced, for score_clusters.py.

    Demoting a merge to a suggestion means the candidate stem stands alone until
    a human approves it, so each vetoed cand goes back to its own brand. Undoing
    is exact rather than approximate: cluster_records admits a cand exactly once
    and never lets it seed a cluster (`if cand in stem_to_brand: continue`).

    This script does not score the result -- that stays with score_clusters.py,
    which is the scorer of record.
    """
    demoted = {m["cand_stem"] for m in site2 if VETOES[veto](m)}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["row_id", "brand_cluster", "sub_cluster", "entity_id"])
        w.writeheader()
        for r in results:
            brand = f"BRAND_{r['stem_name']}" if r["stem_name"] in demoted else r["brand_cluster"]
            w.writerow({"row_id": r["row_id"], "brand_cluster": brand,
                        "sub_cluster": r["sub_cluster"], "entity_id": ""})
    print(f"\ncounterfactual veto={veto}: {len(demoted)} merges demoted -> {out}")
    print(f"  score it:  PYTHONPATH=. .venv/bin/python -m scripts.score_clusters --clusters {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, type=Path,
                    help="complaint-shaped CSV (cluster_labels_v1.csv or a synthetic set)")
    ap.add_argument("--wratio-floor", type=float, default=85.0)
    ap.add_argument("--out", type=Path, default=None,
                    help="default output/merge_evidence_<input-stem>.csv")
    ap.add_argument("--labels", action="store_true",
                    help="join against true_brand_id and report which conditions "
                         "catch the merges that are actually wrong (requires an "
                         "--input carrying a true_brand_id column)")
    ap.add_argument("--veto", choices=sorted(VETOES),
                    help="emit the clusters CSV this veto would produce, for score_clusters.py")
    ap.add_argument("--emit-clusters", type=Path, default=None,
                    help="path for --veto output; default output/merge_veto_<veto>.csv")
    args = ap.parse_args()

    records = load_records(args.input)
    merge_log: list[dict] = []
    # The full input rows are passed through so a true_brand_id column, when the
    # input carries one, survives onto the processed records for the join below.
    results = cluster_records(records, wratio_floor=args.wratio_floor, merge_log=merge_log)

    out = args.out or Path("output") / f"merge_evidence_{args.input.stem}.csv"
    write_csv(merge_log, out)

    site1 = [r for r in merge_log if r["site"] == "stem_collapse"]
    site2 = [r for r in merge_log if r["site"] == "candidate_admission"]

    print(f"input:  {args.input} ({len(records)} rows)")
    print(f"output: {out} ({len(merge_log)} evidence records)")
    report_site_1(site1)
    report_site_2(site2, args.wratio_floor)
    report_headline(site1, site2)

    if args.labels:
        if not all("true_brand_id" in r for r in results):
            ap.error(f"--labels needs a true_brand_id column; {args.input} has none")
        report_against_truth(site1, site2, results)

    if args.veto:
        emit_counterfactual(
            results, site2, args.veto,
            args.emit_clusters or Path("output") / f"merge_veto_{args.veto}.csv",
        )


if __name__ == "__main__":
    main()
