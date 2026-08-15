"""Build a human-review queue of proposed same-premise entity groups.

Read-only proposal artifact. Reads only `data/reference/dc_businesses.csv`
and reuses (never edits) tested functions from `src/clean_names.py`,
`src/clean_addresses.py`, and `src/disambiguate.py`. Writes exactly one new
CSV; refuses to overwrite it if it already exists. Never touches the
resolver, the registry, or any evaluation file — this is a proposal for a
human reviewer, not an automated decision.

Grouping key (for why this is narrower than a plain "shared address" or
"shared brand token" rule, see the CVS diagnosis --
output/cvs_regression_diagnosis_20260728.md, removed in 3c9dbb3, recoverable
with `git show 3c9dbb3^:output/cvs_regression_diagnosis_20260728.md`; EVAL.md
blocks 3-4 narrate the same finding): two rows at the same
standardized address are linked if one registered name, after store-number
and stopword stripping, is an ordered token-prefix of the other, or if a
`dba`/`d/b/a`/`t/a`/`trading as`/`doing business as` alias in one name
prefix-matches the other. This rule was confirmed (in the audit that
preceded this script) to catch both real CVS same-premise duplicate
licenses while correctly rejecting two known false-positive shapes already
in the registry (Grubb's Pharmacy, Busboys and Poets) that a looser
"shared distinctive token" rule wrongly merges.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/build_entity_group_review_queue.py
"""

import csv
import hashlib
import os
import re
import sys
from collections import defaultdict

import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

from src.clean_addresses import parse_address, standardize_address
from src.clean_names import _strip_numeric_tokens, normalize_name
from src.disambiguate import _NAME_STOPWORDS, _name_leads_candidate

REGISTRY_PATH = os.path.join(_ROOT, "data", "reference", "dc_businesses.csv")
OUTPUT_PATH = os.path.join(
    _ROOT, "data", "reference", "entity_group_review_queue_20260728.csv"
)

# A bare category word ("CONCESSIONS", "TAG") shared by this many or more
# rows at one address is treated as vocabulary, not a brand -- see the
# 1500 Capitol St SE example in the audit. The row still appears in the
# queue (this is a review artifact, nothing is silently dropped); it is
# just algorithmically flagged HIGH risk rather than left unflagged.
_LOCAL_RESIDUAL_FLAG_THRESHOLD = 3

_DBA_RE = re.compile(
    r"\b(DBA|D/B/A|T/A|TRADING AS|DOING BUSINESS AS)\b", re.IGNORECASE
)

CSV_COLUMNS = [
    "group_id",
    "standardized_address",
    "proposed_canonical_entity_id",
    "source_entity_ids",
    "registered_names",
    "business_types",
    "group_size",
    "grouping_evidence",
    "residual_name_key",
    "local_same_residual_name_count",
    "review_status",
    "reviewer_notes",
    "risk_flag",
    "known_case",
]

# Manually seeded cases, layered on top of the algorithm -- not decided by
# it. See the plan for why each pair is here.
_CVS_SEEDS = [
    (frozenset({"Bc21643d5557e", "Bd2eda04e9525"}), "CVS_TARGET_REVIEW", "LOW"),
    (frozenset({"Bfcc0473e7b66", "Baf6d3e21d9a7"}), "CVS_TARGET_REVIEW", "LOW"),
]
# These two pairs are NOT expected to link algorithmically -- the narrow
# rule correctly rejects both (confirmed in the audit). They are
# force-inserted as their own rows so a reviewer sees the calibration
# examples the grouping rule was designed against.
_REJECT_SEED_PAIRS = [
    (frozenset({"D81f452a5e366", "B095f2fdd7e0b"}), "KNOWN_REJECT", "HIGH"),  # Grubb's Pharmacy
    (frozenset({"B9ca3a42c0025", "B4bc33ba517ab"}), "KNOWN_REJECT", "HIGH"),  # Busboys and Poets
]
_CONCESSIONS_ADDRESS_PREFIX = "1500 CAPITOL ST SE"


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _residual_tokens(name: str) -> list:
    core = _strip_numeric_tokens(normalize_name(name))
    return [t for t in core.split() if t not in _NAME_STOPWORDS]


def _prefix_match(name_a: str, name_b: str) -> bool:
    ta, tb = _residual_tokens(name_a), _residual_tokens(name_b)
    if not ta or not tb:
        return False
    if len(ta) <= len(tb) and tb[: len(ta)] == ta:
        return True
    if len(tb) <= len(ta) and ta[: len(tb)] == tb:
        return True
    return False


def _dba_alias(name: str):
    m = _DBA_RE.search(name)
    if not m:
        return None
    return name[m.end():].strip(" .,:-")


def link_evidence(name_a: str, name_b: str) -> set:
    """Evidence types linking two names at the same address, or empty set if unlinked."""
    evidence = set()
    if (
        _prefix_match(name_a, name_b)
        or _name_leads_candidate(name_a, name_b)
        or _name_leads_candidate(name_b, name_a)
    ):
        evidence.add("ordered_prefix")
    alias_a = _dba_alias(name_a)
    if alias_a and _prefix_match(alias_a, name_b):
        evidence.add("dba_alias")
    alias_b = _dba_alias(name_b)
    if alias_b and _prefix_match(alias_b, name_a):
        evidence.add("dba_alias")
    return evidence


def _normalized_key(registered_name: str, address_line1: str) -> str:
    # Mirrors src/entity_ids.py's own (registered_name, address_line1)
    # normalization convention for its collision tie-break, reimplemented
    # locally rather than importing that module's private helper.
    parts = [
        re.sub(r"\s+", " ", str(v or "").strip()).upper()
        for v in (registered_name, address_line1)
    ]
    return "|".join(parts)


class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _load_rows(df: pd.DataFrame) -> list:
    rows = []
    for row in df.itertuples(index=False):
        rows.append(
            {
                "entity_id": row.entity_id,
                "registered_name": row.registered_name,
                "address_line1": row.address_line1,
                "business_type": row.business_type,
                "standardized_address": standardize_address(parse_address(row.address_line1)),
            }
        )
    return rows


def _bucket_by_address(rows: list) -> dict:
    by_addr = defaultdict(list)
    for r in rows:
        by_addr[r["standardized_address"]].append(r)
    return by_addr


def _residual_name_key(members: list) -> str:
    candidates = [" ".join(_residual_tokens(m["registered_name"])) for m in members]
    candidates = [c for c in candidates if c]
    if not candidates:
        return ""
    candidates.sort(key=lambda c: (len(c.split()), c))
    return candidates[0]


def _local_same_residual_count(bucket: list, residual_key: str) -> int:
    if not residual_key:
        return 0
    count = 0
    for r in bucket:
        if " ".join(_residual_tokens(r["registered_name"])) == residual_key:
            count += 1
    return count


def _proposed_canonical(members: list) -> str:
    best = min(
        members,
        key=lambda r: (
            _normalized_key(r["registered_name"], r["address_line1"]),
            str(r["registered_name"]),
            str(r["address_line1"]),
        ),
    )
    return best["entity_id"]


def _group_id(entity_ids) -> str:
    digest = hashlib.sha256("|".join(sorted(entity_ids)).encode("utf-8")).hexdigest()
    return f"GRP{digest[:12]}"


def _make_group_record(standardized_address: str, members: list, evidence: set, bucket: list) -> dict:
    members_sorted = sorted(members, key=lambda r: r["entity_id"])
    entity_ids = [m["entity_id"] for m in members_sorted]
    residual_key = _residual_name_key(members)
    local_count = _local_same_residual_count(bucket, residual_key)

    if evidence == {"ordered_prefix", "dba_alias"}:
        evidence_label = "both"
    elif evidence:
        evidence_label = next(iter(evidence))
    else:
        evidence_label = "none"

    risk_flag = "HIGH" if local_count >= _LOCAL_RESIDUAL_FLAG_THRESHOLD else ""

    return {
        "group_id": _group_id(entity_ids),
        "standardized_address": standardized_address,
        "proposed_canonical_entity_id": _proposed_canonical(members),
        "source_entity_ids": " | ".join(entity_ids),
        "registered_names": " | ".join(m["registered_name"] for m in members_sorted),
        "business_types": " | ".join(str(m["business_type"]) for m in members_sorted),
        "group_size": len(members),
        "grouping_evidence": evidence_label,
        "residual_name_key": residual_key,
        "local_same_residual_name_count": local_count,
        "review_status": "",
        "reviewer_notes": "",
        "risk_flag": risk_flag,
        "known_case": "",
        "_entity_id_set": frozenset(entity_ids),
    }


def build_groups(rows: list, by_addr: dict) -> list:
    groups = []
    for addr, bucket in by_addr.items():
        if len(bucket) < 2:
            continue
        n = len(bucket)
        uf = _UnionFind(n)
        pair_evidence = {}
        for i in range(n):
            for j in range(i + 1, n):
                ev = link_evidence(bucket[i]["registered_name"], bucket[j]["registered_name"])
                if ev:
                    uf.union(i, j)
                    pair_evidence[(i, j)] = ev

        components = defaultdict(list)
        for i in range(n):
            components[uf.find(i)].append(i)

        for member_idxs in components.values():
            if len(member_idxs) < 2:
                continue
            member_set = set(member_idxs)
            evidence = set()
            for (i, j), ev in pair_evidence.items():
                if i in member_set and j in member_set:
                    evidence |= ev
            members = [bucket[i] for i in member_idxs]
            groups.append(_make_group_record(addr, members, evidence, bucket))
    return groups


def _force_insert_reject_seeds(groups: list, rows: list, by_addr: dict) -> list:
    """Add the known-reject calibration pairs even though the algorithm
    correctly never links them -- see module docstring."""
    by_id = {r["entity_id"]: r for r in rows}
    existing_sets = {g["_entity_id_set"] for g in groups}
    for id_set, known_case, risk_flag in _REJECT_SEED_PAIRS:
        if id_set in existing_sets:
            continue  # already present algorithmically; seeding below will tag it
        members = [by_id[eid] for eid in id_set if eid in by_id]
        if len(members) != len(id_set):
            missing = id_set - {m["entity_id"] for m in members}
            raise SystemExit(f"Seed entity_id(s) not found in registry: {sorted(missing)}")
        addr = members[0]["standardized_address"]
        bucket = by_addr.get(addr, members)
        record = _make_group_record(addr, members, set(), bucket)
        record["known_case"] = known_case
        record["risk_flag"] = risk_flag
        groups.append(record)
    return groups


def _apply_known_case_seeds(groups: list) -> None:
    by_set = {g["_entity_id_set"]: g for g in groups}

    for id_set, known_case, risk_flag in _CVS_SEEDS:
        g = by_set.get(id_set)
        if g is None:
            raise SystemExit(
                f"Expected CVS pair {sorted(id_set)} did not form a group algorithmically; "
                "grouping logic needs review before this seed can be applied."
            )
        g["known_case"] = known_case
        g["risk_flag"] = risk_flag

    for id_set, known_case, risk_flag in _REJECT_SEED_PAIRS:
        g = by_set.get(id_set)
        if g is not None:
            g["known_case"] = known_case
            g["risk_flag"] = risk_flag

    for g in groups:
        if g["standardized_address"].startswith(_CONCESSIONS_ADDRESS_PREFIX) and g[
            "residual_name_key"
        ] == "CONCESSIONS":
            g["known_case"] = "KNOWN_REJECT"
            g["risk_flag"] = "HIGH"


def main():
    if os.path.exists(OUTPUT_PATH):
        raise SystemExit(
            f"Refusing to overwrite existing output: {OUTPUT_PATH}\n"
            "Move or remove it first if you intend to regenerate the queue."
        )

    hash_before = sha256_file(REGISTRY_PATH)

    df = pd.read_csv(REGISTRY_PATH)
    rows = _load_rows(df)
    by_addr = _bucket_by_address(rows)

    groups = build_groups(rows, by_addr)
    groups = _force_insert_reject_seeds(groups, rows, by_addr)
    _apply_known_case_seeds(groups)

    groups.sort(key=lambda g: (g["standardized_address"], g["group_id"]))

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for g in groups:
            writer.writerow(g)

    hash_after = sha256_file(REGISTRY_PATH)
    if hash_before != hash_after:
        raise SystemExit(
            "FATAL: dc_businesses.csv changed during this run "
            f"({hash_before} -> {hash_after}). This should be impossible; "
            "the registry is only ever opened for reading."
        )

    sizes = defaultdict(int)
    for g in groups:
        sizes[g["group_size"]] += 1

    print(f"dc_businesses.csv sha256 (before): {hash_before}")
    print(f"dc_businesses.csv sha256 (after):  {hash_after}")
    print(f"Wrote {len(groups)} group rows to {OUTPUT_PATH}")
    print(f"Group-size distribution: {dict(sorted(sizes.items()))}")


if __name__ == "__main__":
    main()
