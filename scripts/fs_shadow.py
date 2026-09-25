"""Run the Fellegi-Sunter scorer in shadow beside the rules and report.

    PYTHONPATH=. .venv/bin/python scripts/fs_shadow.py --out-dir docs/fs_shadow \
        [--decisions PAIRS.csv ...]

Changes no shipped outcome: it reads the registry and the Tier A files, runs
`process_complaints` and src/fs_scorer.py side by side, and writes

    summary.json       headline comparison: rules vs scorer, Tier A and decisions
    disagreements.csv  every complaint where the two policies differ
    calibration.csv    predicted vs observed match rate per probability bin
    calibration.svg    the same, drawn
    model.json         fitted m, u, prior, weights and thresholds

EM sees only the complaint text, never a label. The two thresholds are then
set on Tier A: `t_high` is the lowest cut whose auto-resolved complaints stay
within --target-fp wrong, and `t_low` the highest cut that leaves at most
--target-fn of the resolvable complaints at NO_MATCH. Tier A is therefore
in-sample for the thresholds; the reviewer decisions (--decisions, the
src/labels.py export) never touch them.
"""

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from src import fs_scorer as fs  # noqa: E402
from src.pipeline import process_complaints  # noqa: E402

REFERENCE_PATH = "data/reference/dc_businesses.csv"
TARGETS_PATH = "eval/targets.json"
# Unlabelled complaint text for EM, beyond Tier A.
EXTRA_POOL = ("data/synthetic/eval_stress_cases_v1_150.csv", "data/synthetic/sample_complaints.csv")
RESOLVED = {"HIGH", "MEDIUM"}
BINS = np.array([0, 0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0000001])


def _read_complaints(path: str) -> pd.DataFrame:
    """A complaint file under the Tier A column names (the stress set uses
    case_id and entered_name)."""
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    return frame.rename(columns={"case_id": "complaint_id", "entered_name": "entered_business_name"})


def _outcome(confidence: str) -> str:
    confidence = str(confidence).strip().upper()
    return "RESOLVE" if confidence in RESOLVED else confidence


def score_complaints(registry, model, frame: pd.DataFrame, rules: pd.DataFrame):
    """Per complaint: the best candidate and its probability, plus every pair."""
    best, pairs = [], []
    for complaint, rule in zip(frame.itertuples(index=False), rules.itertuples(index=False)):
        name, address = complaint.entered_business_name, complaint.entered_address
        ids = fs.candidates(registry, name, address, extra_ids=[getattr(rule, "entity_id", None)])
        if not ids:
            best.append((None, 0.0))
            continue
        X = fs.encode([fs.compare(registry, name, address, e) for e in ids])
        p = fs.probability(model, X)
        if ONE_MATCH:
            p = fs.one_match_probability(p)
        top = int(np.argmax(p))
        best.append((ids[top], float(p[top])))
        pairs.extend((complaint.complaint_id, e, float(q)) for e, q in zip(ids, p))
    return best, pairs


def encode_pool(registry, frames) -> np.ndarray:
    rows = []
    for frame in frames:
        for c in frame.itertuples(index=False):
            for e in fs.candidates(registry, c.entered_business_name, c.entered_address):
                rows.append(fs.compare(registry, c.entered_business_name, c.entered_address, e))
    return fs.encode(rows)


RANDOM_PAIRS_PER_COMPLAINT = 20
# Score with the one-match constraint (fs.one_match_probability); --pairwise
# turns it off.
ONE_MATCH = True


def random_pairs(registry, frames, seed: int = 0) -> np.ndarray:
    """Each complaint against random registry rows: the non-match sample u
    is estimated from. Seeded, so every run fits the same model."""
    rng = np.random.default_rng(seed)
    ids = registry.frame["entity_id"].to_numpy()
    rows = []
    for frame in frames:
        for c in frame.itertuples(index=False):
            for e in rng.choice(ids, RANDOM_PAIRS_PER_COMPLAINT, replace=False):
                rows.append(fs.compare(registry, c.entered_business_name, c.entered_address, e))
    return fs.encode(rows)


def choose_thresholds(table: pd.DataFrame, target_fp: float, target_fn: float) -> tuple[float, float]:
    grid = np.unique(np.concatenate([[0.0, 1.0], table["fs_p"].to_numpy()]))
    t_high = 1.0
    for t in grid:
        auto = table[table["fs_p"] >= t]
        wrong = (auto["truth_outcome"] != "RESOLVE") | (auto["fs_id"] != auto["expected_entity_id"])
        if len(auto) and wrong.mean() <= target_fp:
            t_high = float(t)
            break
    resolvable = table[table["truth_outcome"] == "RESOLVE"]
    t_low = 0.0
    for t in grid[grid <= t_high]:
        if (resolvable["fs_p"] < t).mean() <= target_fn:
            t_low = float(t)
    return t_high, t_low


def _correct(outcome, entity_id, truth_outcome, truth_id) -> bool:
    return outcome == truth_outcome and (outcome != "RESOLVE" or entity_id == truth_id)


def summarise(table: pd.DataFrame, prefix: str) -> dict:
    outcome, entity = table[f"{prefix}_outcome"], table[f"{prefix}_id"]
    resolved = outcome == "RESOLVE"
    wrong_merge = resolved & ((table["truth_outcome"] != "RESOLVE") | (entity != table["expected_entity_id"]))
    missed = (table["truth_outcome"] == "RESOLVE") & ~resolved
    correct = [
        _correct(o, e, t, i)
        for o, e, t, i in zip(outcome, entity, table["truth_outcome"], table["expected_entity_id"])
    ]
    return {"complaints": len(table), "correct": int(sum(correct)), "wrong_merge": int(wrong_merge.sum()),
            "missed": int(missed.sum()), "auto_resolved": int(resolved.sum())}


def calibration(pairs: pd.DataFrame) -> pd.DataFrame:
    pairs = pairs.assign(bin=pd.cut(pairs["p"], BINS, right=False))
    grouped = pairs.groupby("bin", observed=True)
    return pd.DataFrame({
        "pairs": grouped.size(),
        "mean_predicted": grouped["p"].mean(),
        "observed_match_rate": grouped["label"].mean(),
    }).reset_index().assign(bin=lambda d: d["bin"].astype(str))


def calibration_svg(curve: pd.DataFrame) -> str:
    size, pad = 360, 40
    plot = size - 2 * pad

    def xy(p, q):
        return pad + p * plot, size - pad - q * plot

    points = " ".join(f"{x:.1f},{y:.1f}" for x, y in (xy(p, q) for p, q in
                      zip(curve["mean_predicted"], curve["observed_match_rate"])))
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{2 + min(6, np.log10(n + 1) * 2):.1f}" fill="#2b6cb0"/>'
        for (x, y), n in ((xy(p, q), n) for p, q, n in
                          zip(curve["mean_predicted"], curve["observed_match_rate"], curve["pairs"]))
    )
    x0, y0 = xy(0, 0)
    x1, y1 = xy(1, 1)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" font-family="sans-serif" font-size="11">'
        f'<rect width="{size}" height="{size}" fill="white"/>'
        f'<rect x="{pad}" y="{pad}" width="{plot}" height="{plot}" fill="none" stroke="#999"/>'
        f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="#bbb" stroke-dasharray="4 3"/>'
        f'<polyline points="{points}" fill="none" stroke="#2b6cb0" stroke-width="1.5"/>{dots}'
        f'<text x="{size / 2}" y="{size - 8}" text-anchor="middle">predicted match probability</text>'
        f'<text x="12" y="{size / 2}" text-anchor="middle" transform="rotate(-90 12 {size / 2})">observed match rate</text>'
        f'<text x="{pad}" y="{pad - 10}">Tier A pairs, dot size ~ log pair count</text></svg>'
    )


def load_decisions(paths, tier_a: dict) -> pd.DataFrame:
    """Reviewer decisions joined back to the complaint text they were made on."""
    if not paths:
        return pd.DataFrame()
    decisions = pd.concat([pd.read_csv(p, dtype=str, keep_default_na=False) for p in paths])
    decisions = decisions[decisions["label"] == "1"]
    sources = {os.path.splitext(os.path.basename(p))[0]: p for p in list(tier_a) + list(EXTRA_POOL)}
    rows = []
    for d in decisions.itertuples(index=False):
        if d.dataset not in sources:
            continue
        frame = _read_complaints(sources[d.dataset])
        match = frame[frame["complaint_id"] == d.row_key]
        if len(match):
            rows.append({"complaint_id": f"{d.dataset}:{d.row_key}",
                         "entered_business_name": match.iloc[0]["entered_business_name"],
                         "entered_address": match.iloc[0]["entered_address"],
                         "expected_entity_id": d.candidate_entity_id, "truth_outcome": "RESOLVE"})
    return pd.DataFrame(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--decisions", nargs="*", default=[])
    parser.add_argument("--target-fp", type=float, default=0.01)
    parser.add_argument("--target-fn", type=float, default=0.05)
    parser.add_argument("--free-em", action="store_true",
                        help="Let EM estimate u too (it learns 'same address', not 'same business')")
    parser.add_argument("--pairwise", action="store_true",
                        help="Score each pair alone instead of under the one-match constraint")
    args = parser.parse_args()
    global ONE_MATCH
    ONE_MATCH = not args.pairwise

    reference = pd.read_csv(REFERENCE_PATH)
    registry = fs.Registry(reference)
    with open(TARGETS_PATH, encoding="utf-8") as handle:
        tier_a_paths = json.load(handle)["tier_a"]
    tier_a = pd.concat(
        [pd.read_csv(p, dtype=str, keep_default_na=False).assign(suite=os.path.basename(p)) for p in tier_a_paths],
        ignore_index=True,
    )
    tier_a["complaint_id"] = tier_a["suite"] + ":" + tier_a["complaint_id"]
    tier_a["truth_outcome"] = tier_a["expected_outcome"].map(_outcome)
    pool = [tier_a] + [_read_complaints(p) for p in EXTRA_POOL]

    X_pool = encode_pool(registry, pool)
    if args.free_em:
        model = fs.fit_em(X_pool)
    else:
        complaints = sum(len(frame) for frame in pool)
        model = fs.fit_em(X_pool, prior=complaints / len(X_pool), prior_fixed=True,
                          u_fixed=fs.estimate_u(random_pairs(registry, pool)))
    print(f"EM ({'free' if args.free_em else 'u anchored'}): {model.iterations} iterations, prior {model.prior:.4f}")

    rules = process_complaints(tier_a[["complaint_id", "entered_business_name", "entered_address"]], reference)
    best, pairs = score_complaints(registry, model, tier_a, rules)
    table = tier_a.assign(
        rules_id=rules["entity_id"].fillna("").to_numpy(),
        rules_outcome=rules["confidence"].map(_outcome).to_numpy(),
        fs_id=[b[0] or "" for b in best],
        fs_p=[b[1] for b in best],
    )
    t_high, t_low = choose_thresholds(table, args.target_fp, args.target_fn)
    table["fs_outcome"] = [fs.decide(p, t_high, t_low) for p in table["fs_p"]]

    os.makedirs(args.out_dir, exist_ok=True)
    differ = (table["rules_outcome"] != table["fs_outcome"]) | (
        (table["rules_outcome"] == "RESOLVE") & (table["rules_id"] != table["fs_id"])
    )
    report_cols = ["complaint_id", "entered_business_name", "entered_address", "expected_entity_id",
                   "truth_outcome", "rules_outcome", "rules_id", "fs_outcome", "fs_id", "fs_p"]
    disagreements = table.loc[differ, report_cols].assign(
        rules_right=lambda d: [_correct(o, e, t, i) for o, e, t, i in
                               zip(d.rules_outcome, d.rules_id, d.truth_outcome, d.expected_entity_id)],
        fs_right=lambda d: [_correct(o, e, t, i) for o, e, t, i in
                            zip(d.fs_outcome, d.fs_id, d.truth_outcome, d.expected_entity_id)],
    )
    disagreements.to_csv(os.path.join(args.out_dir, "disagreements.csv"), index=False)

    pair_frame = pd.DataFrame(pairs, columns=["complaint_id", "entity_id", "p"]).merge(
        tier_a[["complaint_id", "expected_entity_id", "truth_outcome"]], on="complaint_id")
    labelled = pair_frame[pair_frame["truth_outcome"].isin(["RESOLVE", "NO_MATCH"])]
    labelled = labelled.assign(label=(labelled["entity_id"] == labelled["expected_entity_id"])
                               & (labelled["truth_outcome"] == "RESOLVE"))
    curve = calibration(labelled)
    curve.to_csv(os.path.join(args.out_dir, "calibration.csv"), index=False)
    with open(os.path.join(args.out_dir, "calibration.svg"), "w", encoding="utf-8") as handle:
        handle.write(calibration_svg(curve))

    rules_summary, fs_summary = summarise(table, "rules"), summarise(table, "fs")
    decisions = load_decisions(args.decisions, tier_a_paths)
    real = {}
    if len(decisions):
        real_rules = process_complaints(decisions[["complaint_id", "entered_business_name", "entered_address"]], reference)
        real_best, _ = score_complaints(registry, model, decisions, real_rules)
        real_table = decisions.assign(
            rules_id=real_rules["entity_id"].fillna("").to_numpy(),
            rules_outcome=real_rules["confidence"].map(_outcome).to_numpy(),
            fs_id=[b[0] or "" for b in real_best],
            fs_p=[b[1] for b in real_best],
        )
        real_table["fs_outcome"] = [fs.decide(p, t_high, t_low) for p in real_table["fs_p"]]
        real = {"rules": summarise(real_table, "rules"), "fs": summarise(real_table, "fs"),
                "fs_top_is_reviewer_choice": int((real_table["fs_id"] == real_table["expected_entity_id"]).sum())}

    with open(os.path.join(args.out_dir, "model.json"), "w", encoding="utf-8") as handle:
        json.dump({"prior": model.prior, "iterations": model.iterations, "t_high": t_high, "t_low": t_low,
                   "target_fp": args.target_fp, "target_fn": args.target_fn,
                   "m": {f: dict(zip(levels, map(float, model.m[i]))) for i, (f, levels) in enumerate(fs.FEATURES.items())},
                   "u": {f: dict(zip(levels, map(float, model.u[i]))) for i, (f, levels) in enumerate(fs.FEATURES.items())},
                   "weights_log2": model.weights()}, handle, indent=2)

    summary = {"tier_a": {"rules": rules_summary, "fs": fs_summary}, "decisions": real,
               "disagreements": int(differ.sum()),
               "disagreements_rules_right": int(disagreements["rules_right"].sum()),
               "disagreements_fs_right": int(disagreements["fs_right"].sum()),
               "t_high": t_high, "t_low": t_low}
    with open(os.path.join(args.out_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
