"""Score a clustering run against the frozen Tier B label set.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/score_clusters.py \
        --clusters output/clusters.csv

    # determinism gate: two runs over the same input must be byte-identical
    PYTHONPATH=. .venv/bin/python scripts/score_clusters.py \
        --clusters output/run1.csv --determinism-check output/run2.csv

The clusters file is whatever the clusterer emits, keyed by `row_id` from the
label file:

    row_id          required
    brand_cluster   required — the unit of counting
    sub_cluster     optional — the unit of resolution; "UNKNOWN" for the
                    no-determinable-location bucket
    entity_id       optional — the resolved registry id, blank if unresolved

This scorer is Tier B only. Tier A stays with scripts/eval_against_labels.py
and is not touched here.

Nothing is blended into a single number. The two error directions cost
different things on legal case data — a wrong merge inflates a count that
supports action against a business, a missed merge just leaves the data as it
is today — so they are always reported apart. See EVAL.md.
"""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

LABELS = Path("data/eval/cluster_labels_v1.csv")


def _pairs(n: int) -> int:
    return n * (n - 1) // 2


def _tallies(rows: list[dict]) -> tuple[int, int, int]:
    """(agreeing pairs, predicted pairs, true pairs) from the contingency table.

    Computed from counts rather than by enumerating pairs, so it stays linear
    in rows and does not care how big the label set grows.
    """
    predicted = Counter(r["brand_cluster"] for r in rows)
    truth = Counter(r["true_brand_id"] for r in rows)
    cells = Counter((r["brand_cluster"], r["true_brand_id"]) for r in rows)
    return (
        sum(_pairs(n) for n in cells.values()),
        sum(_pairs(n) for n in predicted.values()),
        sum(_pairs(n) for n in truth.values()),
    )


def pairwise(rows: list[dict], source: str | None = None) -> tuple[float, float]:
    """Pairwise precision and recall of `brand_cluster` against `true_brand_id`.

    With `source`, scores the pairs with **at least one endpoint** of that
    source, by subtracting the tally over the rows that are not of it. Scoring
    the source's rows in isolation instead would be vacuous here and quietly
    so: the synthetic rows are one per brand, so among themselves they contain
    no true pairs at all and would report a flawless 0% / 0% no matter what the
    clusterer did with them. The question worth asking about a brand-only
    SAFEWAY row is whether it joined the SAFEWAY cluster, and that pair has one
    endpoint in each source.
    """
    agree, pred_pairs, true_pairs = _tallies(rows)
    if source is not None:
        others = [r for r in rows if r["source"] != source]
        o_agree, o_pred, o_true = _tallies(others)
        agree, pred_pairs, true_pairs = agree - o_agree, pred_pairs - o_pred, true_pairs - o_true

    # A run that merges nothing has no predicted pairs to be wrong about. That
    # is a perfect wrong-merge rate and zero value delivered, which is why
    # missed-merge is reported beside it and never averaged with it.
    precision = agree / pred_pairs if pred_pairs else 1.0
    recall = agree / true_pairs if true_pairs else 1.0
    return precision, recall


def brand_only_attach(rows: list[dict]) -> tuple[float, int]:
    """Share of blank-location rows that landed in their brand's home cluster.

    The demo's headline shape — someone types a bare brand name and no address
    — so it gets its own number rather than being folded into a rate that
    averages it away.
    """
    by_brand = defaultdict(list)
    for r in rows:
        by_brand[r["true_brand_id"]].append(r)

    blanks = attached = 0
    for members in by_brand.values():
        votes = Counter(r["brand_cluster"] for r in members)
        home = min(votes, key=lambda c: (-votes[c], c))
        for r in members:
            if (r["true_location_entity_id"] or "").strip():
                continue
            blanks += 1
            attached += r["brand_cluster"] == home
    return (attached / blanks if blanks else 1.0), blanks


def counts(rows: list[dict]) -> tuple[float, int, list[tuple[str, int, int]]]:
    """Count-exact %, max overcount, and the per-brand detail behind them.

    A brand's *reported* count is the size of the predicted cluster that holds
    the plurality of its rows — that is the cluster a reader of the aggregate
    screen would read the brand's number off. Ties break on cluster id so the
    result does not depend on dict ordering.
    """
    by_brand = defaultdict(list)
    for r in rows:
        by_brand[r["true_brand_id"]].append(r)
    cluster_size = Counter(r["brand_cluster"] for r in rows)

    detail = []
    for brand in sorted(by_brand):
        members = by_brand[brand]
        votes = Counter(r["brand_cluster"] for r in members)
        home = min(votes, key=lambda c: (-votes[c], c))
        detail.append((brand, cluster_size[home], len(members)))

    exact = sum(1 for _, reported, true in detail if reported == true)
    over = max((reported - true for _, reported, true in detail), default=0)
    return exact / len(detail) if detail else 1.0, over, detail


def location(rows: list[dict], source: str | None = None) -> tuple[float, int]:
    """Accuracy of `entity_id` within brands whose plurality cluster is right.

    Restricted to those brands deliberately: an entity_id attached to a row
    that landed in the wrong brand cluster is already counted as a brand-tier
    error, and counting it twice would make the location number a second,
    noisier view of the first.
    """
    by_brand = defaultdict(list)
    for r in rows:
        by_brand[r["true_brand_id"]].append(r)

    judged = correct = 0
    for members in by_brand.values():
        votes = Counter(r["brand_cluster"] for r in members)
        home = min(votes, key=lambda c: (-votes[c], c))
        for r in members:
            if r["brand_cluster"] != home:
                continue
            if source is not None and r["source"] != source:
                continue
            judged += 1
            expected = (r["true_location_entity_id"] or "").strip()
            got = (r.get("entity_id") or "").strip()
            if got == expected:
                correct += 1
    return (correct / judged if judged else 1.0), judged


def unknown_rate(rows: list[dict]) -> float | None:
    """Share of rows the clusterer put in the no-determinable-location bucket.

    A health signal, not a pass/fail: a high rate is honest when the file is
    mostly brand-only rows. None when the clusterer emits no sub_cluster column.
    """
    if not any("sub_cluster" in r for r in rows):
        return None
    return sum(1 for r in rows if (r.get("sub_cluster") or "").strip().upper() == "UNKNOWN") / len(rows)


def report(rows: list[dict]) -> None:
    """The four brand metrics, the location tier, and the health signals."""
    precision, recall = pairwise(rows)
    exact, over, _ = counts(rows)
    loc, judged = location(rows)
    unk = unknown_rate(rows)
    attach, blanks = brand_only_attach(rows)

    print(f"\nBRAND TIER  ({len(rows)} rows, {len({r['true_brand_id'] for r in rows})} brands)")
    print("-" * 74)
    print(f"  Wrong-merge rate    {1 - precision:7.2%}   two businesses counted as one (dangerous)")
    print(f"  Missed-merge rate   {1 - recall:7.2%}   variants left apart (no value added)")
    print(f"  Count-exact         {exact:7.2%}   brands whose reported count is the true count")
    print(f"  Max overcount       {over:7d}   largest single reported - true")

    print("\nLOCATION TIER")
    print("-" * 74)
    print(f"  Location accuracy   {loc:7.2%}   of {judged} rows in a correct brand cluster")

    print("\nHEALTH SIGNALS")
    print("-" * 74)
    print(f"  Unknown-bucket      {'    n/a' if unk is None else f'{unk:7.2%}'}   rows with no determinable location")
    print(f"  Brand-only attach   {attach:7.2%}   of {blanks} address-less rows reached their brand")

    # Broken out because the sources have different weaknesses: registry_derived
    # rows carry no typos, and the synthetic rows exist only to exercise the
    # no-location path. Count-exact and max overcount are deliberately absent
    # here — they are properties of the whole file, and a per-source "reported
    # count" would be a count of a file nobody has.
    sources = sorted({r["source"] for r in rows})
    if len(sources) > 1:
        print("\nBY SOURCE  (pairs with at least one endpoint of that source)")
        print("-" * 74)
        print(f"  {'source':<20}{'rows':>6}{'wrong-merge':>14}{'missed-merge':>14}{'location':>12}")
        for source in sources:
            n = sum(1 for r in rows if r["source"] == source)
            p, rc = pairwise(rows, source)
            lo, lj = location(rows, source)
            print(f"  {source:<20}{n:>6}{1 - p:>13.2%}{1 - rc:>14.2%}{lo:>11.2%} ({lj})")


def load(clusters_path: Path) -> list[dict]:
    labels = {r["row_id"]: r for r in csv.DictReader(LABELS.open())}
    predicted = {r["row_id"]: r for r in csv.DictReader(clusters_path.open())}

    missing = set(labels) - set(predicted)
    if missing:
        raise SystemExit(
            f"{len(missing)} labelled rows absent from {clusters_path} "
            f"(e.g. {sorted(missing)[:5]}) — every label row must be clustered or "
            f"the metrics describe a different file than the one they name"
        )

    return [{**labels[row_id], **predicted[row_id]} for row_id in sorted(labels)]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clusters", required=True, type=Path)
    ap.add_argument(
        "--determinism-check",
        type=Path,
        help="A second run over the same input; must be byte-identical",
    )
    args = ap.parse_args()

    if args.determinism_check:
        a = args.clusters.read_bytes()
        b = args.determinism_check.read_bytes()
        print(f"Determinism gate: {'PASS' if a == b else 'FAIL — runs differ'}")
        if a != b:
            raise SystemExit(1)

    rows = load(args.clusters)
    report(rows)

    _, _, detail = counts(rows)
    worst = sorted(detail, key=lambda d: -(d[1] - d[2]))[:10]
    if worst and worst[0][1] > worst[0][2]:
        print("\nLargest overcounts")
        print("-" * 72)
        for brand, reported, true in worst:
            if reported > true:
                print(f"  {brand:<44} reported {reported:4d}  true {true:4d}")


if __name__ == "__main__":
    main()
