"""Unit tests for Stage 0a (Brand Clustering) and Stage 0b (Location Sub-Clustering) in src/clustering.py."""

import pytest
from src.brand_merge_decisions import merge_key
from src.clustering import (
    cluster_records,
    compute_corpus_generic_tokens,
    extract_stem,
    get_trigrams,
)


def test_trigram_extraction():
    trigrams = get_trigrams("STUBHUB")
    assert "STU" in trigrams
    assert "HUB" in trigrams
    assert len(trigrams) == 5


def test_stem_extraction_number_word_protection():
    # "ONE" -> "1", leading numeric token kept
    stem = extract_stem("1 MEDICAL")
    assert "1" in stem
    assert "MEDICAL" in stem

    # Store numbers stripped when not leading
    stem2 = extract_stem("CVS PHARMACY 402")
    assert "CVS" in stem2
    assert "402" not in stem2


def test_stubhub_clustering_without_registry():
    # Spelling-variant merges: "STUB HUB"/"STUBHUB" carries a margin of 15.0 and
    # merges outright. The transposed typo "SUTBHUB" scrapes the floor at
    # compact_sim 85.71 -- margin 0.71 -- and the merge veto now routes it to
    # review rather than applying it (see tests/test_merge_veto.py for why 4.0).
    #
    # This test was rewritten when the veto landed. It previously asserted all
    # three variants land in one cluster; that outcome is still reachable and
    # still asserted below, but it now requires a reviewer's APPROVED rather
    # than happening silently. This is the missed-merge cost of the veto made
    # concrete (EVAL_ARCHIVE.md: 0.32% -> 0.98%), not a regression to fix by widening
    # the threshold.
    records = [
        {"row_id": "1", "entered_name": "stubhub", "entered_address": ""},
        {"row_id": "2", "entered_name": "sutbhub", "entered_address": ""},
        {"row_id": "3", "entered_name": "Stub Hub Inc", "entered_address": ""},
    ]

    pending = []
    results = cluster_records(records, pending_merges=pending)
    # The unambiguous pair still merges; the typo is proposed, not applied.
    assert {r["row_id"]: r["brand_cluster"] for r in results}["1"] == \
           {r["row_id"]: r["brand_cluster"] for r in results}["3"]
    assert len(pending) == 1
    assert "SUTBHUB" in {pending[0]["seed_stem"], pending[0]["cand_stem"]}

    # Approved by a reviewer, all three land together as they always did.
    approved = {merge_key(pending[0]["seed_stem"], pending[0]["cand_stem"]): "APPROVED"}
    results = cluster_records(records, merge_decisions=approved)
    assert len({r["brand_cluster"] for r in results}) == 1


def test_starbucks_containment_merges_via_wratio():
    # "BRAND" vs "BRAND <descriptor>" containment: ratio/token_sort_ratio score this
    # low (~65-72), but WRatio's partial-ratio component scores it ~90. This is the
    # containment case the wratio_floor parameter is meant to gate on.
    #
    # Seeds are picked by stem frequency (most frequent stem first), and each seed
    # only tests candidates against itself -- an already-claimed stem is never
    # revisited as a candidate for a later seed. So the bare brand name needs to be
    # the most common stem for a 3-way containment chain to fully merge in one pass
    # (matching data/synthetic/sample_complaints.csv, which has two bare "Starbucks"
    # rows); a single bare-name occurrence can lose the seed slot to a longer variant
    # and only pairwise-merge with the descriptor variants it's evaluated against.
    records = [
        {"row_id": "1", "entered_name": "Starbucks", "entered_address": ""},
        {"row_id": "2", "entered_name": "Starbucks", "entered_address": ""},
        {"row_id": "3", "entered_name": "starbucks coffee", "entered_address": ""},
        {"row_id": "4", "entered_name": "the Starbucks near GWU", "entered_address": ""},
    ]
    results = cluster_records(records)
    brand_ids = {r["brand_cluster"] for r in results}
    assert len(brand_ids) == 1


def test_whole_foods_wholefoods_market_merges_via_prefix_precondition():
    # WRatio("WHOLE FOODS", "WHOLEFOODS MARKET") = 85.7, which clears wratio_floor,
    # but that pair never used to reach the wratio_floor comparison: the earlier
    # "shared_distinctive or compact_sim >= 85" precondition gate blocked it first
    # (compact_sim = 76.9 < 85, and "WHOLEFOODS" as a single token shares no
    # distinctive token with "WHOLE" / "FOODS" -- one side is concatenated). The
    # precondition gate now has a third clause: if one compact stem is a strict
    # prefix of the other (with a 5-char floor on the shorter side, so junk like
    # "EL" can't prefix-match into "ELCAMINO"), the precondition is satisfied too.
    # "WHOLEFOODS" is a prefix of "WHOLEFOODSMARKET", so this pair now merges.
    #
    # Rewritten when the merge veto landed. The prefix precondition still lets
    # this pair reach the score check -- which is what this test is about -- but
    # WRatio comes in at 85.71, a margin of 0.71 over the floor, so the veto
    # proposes the merge instead of applying it. The precondition property is
    # asserted by the pair being *considered* at all (it appears as a proposal
    # rather than never surfacing), and the merge outcome is asserted through
    # the approved path.
    records = [
        {"row_id": "1", "entered_name": "Whole Foods", "entered_address": ""},
        {"row_id": "2", "entered_name": "wholefoods market", "entered_address": ""},
    ]

    pending = []
    results = cluster_records(records, pending_merges=pending)
    assert len({r["brand_cluster"] for r in results}) == 2
    assert len(pending) == 1, "the prefix precondition must still let this pair be considered"
    assert {pending[0]["seed_stem"], pending[0]["cand_stem"]} == {
        "WHOLE FOODS", "WHOLEFOODS MARKET"
    }

    approved = {merge_key("WHOLE FOODS", "WHOLEFOODS MARKET"): "APPROVED"}
    results = cluster_records(records, merge_decisions=approved)
    assert len({r["brand_cluster"] for r in results}) == 1


def test_safeway_walgreens_do_not_merge():
    # Sanity floor: unrelated brands must not merge just because WRatio was added.
    records = [
        {"row_id": "1", "entered_name": "Safeway", "entered_address": ""},
        {"row_id": "2", "entered_name": "Walgreens", "entered_address": ""},
    ]
    results = cluster_records(records)
    brand_ids = {r["brand_cluster"] for r in results}
    assert len(brand_ids) == 2


def test_rule_4b_generic_street_names_do_not_merge():
    # Names with no distinctive tokens (only street nouns/numbers) must not merge
    records = [
        {"row_id": "1", "entered_name": "1314 9TH STREET LLC", "entered_address": "1314 9th St NW"},
        {"row_id": "2", "entered_name": "STEUART 40TH STREET LLC", "entered_address": "40th St NW"},
    ]
    results = cluster_records(records)
    brand_ids = {r["brand_cluster"] for r in results}
    assert len(brand_ids) == 2  # Must remain distinct


def test_location_subclustering_blank_address_never_joins_a_located_subcluster():
    """A row whose own address will not parse carries no location evidence, so
    it must never join a sub-cluster keyed by another row's address -- not
    even when the brand has exactly one known location. Landing it there used
    to feed the spot-check disagreement guard (src/pipeline.py:558-597) a
    member that structurally cannot answer: it resolves to None on its own,
    None never matches the representative's entity_id, and the guard then
    blanks entity_id for EVERY member of the sub-cluster -- including a
    correctly-resolved addressed row. See docs/tasks/TASK_CLUSTER1_blank_address_subcluster.md
    and EVAL_ARCHIVE.md's "Investigation notes -- path agreement" for the two real
    cases this caused. Do not "optimize" this back into an attachment; it is
    not an arbitrary bucketing preference."""
    records = [
        {"row_id": "1", "entered_name": "Safeway", "entered_address": "1700 Columbia Rd NW"},
        {"row_id": "2", "entered_name": "Safeway", "entered_address": "1700 Columbia Rd NW"},
        {"row_id": "3", "entered_name": "Safeway", "entered_address": ""},
    ]
    results = cluster_records(records)
    res_map = {r["row_id"]: r["sub_cluster"] for r in results}
    # The two addressed rows still share their address-keyed sub-cluster...
    assert res_map["1"] == res_map["2"]
    assert res_map["1"] != "UNKNOWN"
    # ...but the blank-address row is isolated in UNKNOWN, even though this
    # brand has exactly one known location.
    assert res_map["3"] == "UNKNOWN"


def test_location_subclustering_multiple_locations_blank_goes_to_unknown():
    records = [
        {"row_id": "1", "entered_name": "Safeway", "entered_address": "1700 Columbia Rd NW"},
        {"row_id": "2", "entered_name": "Safeway", "entered_address": "401 M St SW"},
        {"row_id": "3", "entered_name": "Safeway", "entered_address": ""},
    ]
    results = cluster_records(records)
    res_map = {r["row_id"]: r["sub_cluster"] for r in results}
    # Multiple locations -> blank address routes to UNKNOWN
    assert res_map["3"] == "UNKNOWN"


def test_short_brand_name_acquires_merge_candidates():
    # A short (CVS-shape, 3-char) stem is exactly the case that used to be doubly
    # blocked: the trigram gate required 2 shared trigrams but a 3-char stem only
    # ever produces 1, and compute_corpus_generic_tokens flagged the repeated
    # brand token itself as "generic" once it crossed min_count, emptying the
    # distinctive-token set and tripping the Rule 4b isolated-cluster path. With
    # both fixed, a bare 3-char brand stem must be able to acquire candidates and
    # absorb its descriptor variants -- asserted generically here (single cluster
    # for a family of variants), not by asserting on any specific brand string.
    records = [
        {"row_id": "1", "entered_name": "ABC Pharmacy", "entered_address": ""},
        {"row_id": "2", "entered_name": "abc pharmacy #402", "entered_address": ""},
        {"row_id": "3", "entered_name": "the ABC on 14th", "entered_address": ""},
        {"row_id": "4", "entered_name": "ABC", "entered_address": ""},
    ]
    results = cluster_records(records)
    brand_ids = {r["brand_cluster"] for r in results}
    assert len(brand_ids) == 1


def test_generic_industry_noun_still_classified_generic():
    # Contrast case for the corpus-generic fix: a token that recurs because it is
    # shared trailing vocabulary across DIFFERENT, unrelated businesses (never
    # leads, co-occurs with a diverse set of distinctive tokens) must still be
    # classified generic. This guards against the fix collapsing into "nothing is
    # ever generic anymore."
    names = ["METRO WIRELESS", "CAPITAL WIRELESS", "UNION WIRELESS", "CENTRAL WIRELESS"]
    generic = compute_corpus_generic_tokens(names, min_count=4)
    assert "WIRELESS" in generic


def test_clustering_determinism():
    records = [
        {"row_id": "1", "entered_name": "CVS Pharmacy #402", "entered_address": "14th St NW"},
        {"row_id": "2", "entered_name": "CVS", "entered_address": "14th St NW"},
        {"row_id": "3", "entered_name": "Target", "entered_address": "M St NW"},
    ]
    run1 = cluster_records(records)
    run2 = cluster_records(records)
    assert run1 == run2


def test_admission_guard_passes_split_word_variants_and_blocks_distinct_stems():
    """STUBHUB / STUB HUB share no token but join to the same word, so they merge.

    KDX ENTERPRISES / JK ENTERPRISES share only a structure marker and their
    distinctive tokens are far apart, so the guard keeps them apart.
    """
    split = cluster_records([
        {"row_id": "1", "entered_name": "stubhub", "entered_address": ""},
        {"row_id": "2", "entered_name": "Stub Hub Inc", "entered_address": ""},
    ])
    assert split[0]["brand_cluster"] == split[1]["brand_cluster"]

    apart = cluster_records([
        {"row_id": "1", "entered_name": "KDX Enterprises", "entered_address": ""},
        {"row_id": "2", "entered_name": "JK Enterprises", "entered_address": ""},
    ])
    assert apart[0]["brand_cluster"] != apart[1]["brand_cluster"]
