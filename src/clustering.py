"""Two-tier complaint clustering pass: Stage 0a (Brand Clustering) and Stage 0b (Location Sub-Clustering).

Serves ROADMAP.md item 1 / TASK_B_clustering_pass.md.
Groups raw complaint rows against each other before resolution.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from itertools import permutations
from rapidfuzz import fuzz

from src.aliases import expand_business_alias
from src.brand_merge_decisions import merge_key
from src.clean_addresses import parse_address, standardize_address, STATE_NAMES, _STREET_TYPE_ABBREV
from src.clean_names import normalize_name, _NUMBER_WORDS
from src.config import COMMON_NONBRAND_WORDS, DC_NEIGHBORHOOD_WORDS

# Street type words and state names to consider generic
_STREET_TYPE_WORDS = frozenset(_STREET_TYPE_ABBREV) | frozenset(_STREET_TYPE_ABBREV.values())
_STATE_NAME_WORDS = STATE_NAMES

# Suffixes and common non-brand words
_CORPORATE_SUFFIXES = {
    "INC", "INCORPORATED", "LLC", "LLP", "LP", "CO", "CORP", "CORPORATION",
    "COMPANY", "LTD", "LIMITED", "PC", "PLLC", "USA", "STORE", "STORES",
    "PHARMACY", "PHARMACIES", "GROUP", "SOLUTIONS", "SYSTEMS", "MANAGEMENT",
    "ENTERPRISES", "ENTERPRISE", "ASSOCIATES", "PARTNERS", "HOLDINGS",
    "PROPERTIES", "PROPERTY", "SERVICES", "SERVICE", "INTERNATIONAL", "GLOBAL",
}

# _CORPORATE_SUFFIXES above is one flat set holding three different kinds of
# token, and extract_stem drops all three identically. The split below is
# read-only instrumentation vocabulary: it labels *why* a stem collapse
# happened so the distribution can be measured. It does not change what
# extract_stem drops, and must not be used to.
#
#   legal_form       filing artifacts. Dropping them is nearly always right.
#   structure_marker distinguishes a parent from an operating entity
#                    ("ACME HOLDINGS" vs "ACME"). This is the wrong-merge
#                    generator -- see docs/tasks/TASK_INSTR1_merge_evidence.md.
#   trade_descriptor usually safe; "CVS PHARMACY" -> "CVS" depends on it.
_LEGAL_FORM_SUFFIXES = frozenset({
    "INC", "INCORPORATED", "LLC", "LLP", "LP", "CO", "CORP", "CORPORATION",
    "COMPANY", "LTD", "LIMITED", "PC", "PLLC",
})

_STRUCTURE_MARKER_SUFFIXES = frozenset({
    "GROUP", "HOLDINGS", "ENTERPRISES", "ENTERPRISE", "MANAGEMENT",
    "PROPERTIES", "PROPERTY", "ASSOCIATES", "PARTNERS", "SOLUTIONS",
    "SYSTEMS", "SERVICES", "SERVICE", "INTERNATIONAL", "GLOBAL",
})

_TRADE_DESCRIPTOR_SUFFIXES = frozenset({
    "USA", "STORE", "STORES", "PHARMACY", "PHARMACIES",
})

# Fail loudly at import time if _CORPORATE_SUFFIXES is edited without updating
# the split, rather than silently classifying the new token as unknown and
# reporting a plausible distribution that is quietly incomplete.
_SUFFIX_CLASSES = {
    "legal_form": _LEGAL_FORM_SUFFIXES,
    "structure_marker": _STRUCTURE_MARKER_SUFFIXES,
    "trade_descriptor": _TRADE_DESCRIPTOR_SUFFIXES,
}
assert (
    _LEGAL_FORM_SUFFIXES | _STRUCTURE_MARKER_SUFFIXES | _TRADE_DESCRIPTOR_SUFFIXES
) == frozenset(_CORPORATE_SUFFIXES), (
    "suffix classification is not exhaustive over _CORPORATE_SUFFIXES: "
    f"unclassified={sorted(frozenset(_CORPORATE_SUFFIXES) - _LEGAL_FORM_SUFFIXES - _STRUCTURE_MARKER_SUFFIXES - _TRADE_DESCRIPTOR_SUFFIXES)} "
    f"not-a-suffix={sorted((_LEGAL_FORM_SUFFIXES | _STRUCTURE_MARKER_SUFFIXES | _TRADE_DESCRIPTOR_SUFFIXES) - frozenset(_CORPORATE_SUFFIXES))}"
)
assert sum(len(s) for s in _SUFFIX_CLASSES.values()) == len(_CORPORATE_SUFFIXES), (
    "suffix classes overlap; each token must fall into exactly one class"
)

# Industry / trade nouns that recur across unrelated businesses
_INDUSTRY_NOUNS = {
    "PARKING", "CONSTRUCTION", "CONTRACTOR", "CONTRACTORS", "CONSULTING",
    "CATERING", "CLEANING", "RESTAURANT", "FOOD", "AUTO", "REPAIR", "PLUMBING",
    "HEATING", "ROOFING", "ELECTRIC", "ELECTRICAL", "DENTAL", "MEDICAL", "LAW",
    "LEGAL", "TAX", "FINANCIAL", "ADVISORY", "REALTY", "ESTATE", "SECURITY",
    "LOGISTICS", "TRANSPORT", "TRANSPORTATION", "DEVELOPMENT", "DESIGN",
    "STUDIO", "MEDIA", "PRODUCTIONS", "EVENTS", "HEALTHCARE", "WELLNESS",
    "FITNESS", "SALON", "SPA", "BARBER", "LAUNDRY", "STORAGE", "HOME", "HOMES",
}

# English stop words and common entity filler words
_STOP_WORDS = {
    "THE", "FOR", "OF", "AND", "IN", "ON", "AT", "TO", "A", "AN", "OR", "WITH",
    "BY", "FROM", "ALL", "OUR", "YOUR", "MY", "ITS", "NEW", "OLD", "FIRST", "ONE",
    "CENTER", "CENTERS", "CARE", "HEALTH", "COMMUNITY", "DISTRICT", "FOUNDATION",
    "ORGANIZATION", "ORGANIZING", "ASSOCIATION", "INSTITUTE", "ACADEMY",
    "NORTH", "SOUTH", "EAST", "WEST", "NORTHWEST", "NORTHEAST", "SOUTHWEST", "SOUTHEAST",
    "NW", "NE", "SW", "SE", "STREET", "ST", "AVENUE", "AVE", "ROAD", "RD", "DRIVE", "DR",
    "PLACE", "PL", "BOULEVARD", "BLVD", "COURT", "CT", "WAY", "CIRCLE", "CIR",
    "BUILDING", "SUITE", "STE", "UNIT", "FLOOR", "ROOM", "DEPT", "DEPARTMENT",
    "WASHINGTON", "DC", "MARYLAND", "VIRGINIA", "AMERICA", "AMERICAN", "NATIONAL",
}

_GENERIC_WORDS = (
    frozenset(COMMON_NONBRAND_WORDS)
    | frozenset(DC_NEIGHBORHOOD_WORDS)
    | _STREET_TYPE_WORDS
    | _STATE_NAME_WORDS
    | _CORPORATE_SUFFIXES
    | _INDUSTRY_NOUNS
    | _STOP_WORDS
)

# Digits resulting from number word conversions (e.g. "ONE" -> "1")
_NUMBER_WORD_DIGITS = set(_NUMBER_WORDS.values())


def get_trigrams(text: str) -> set[str]:
    """Extract character 3-grams from a normalized string."""
    cleaned = re.sub(r"\s+", "", text).upper()
    if len(cleaned) < 3:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 3] for i in range(len(cleaned) - 2)}


_STEM_DROPPED_SUFFIXES = _LEGAL_FORM_SUFFIXES | _TRADE_DESCRIPTOR_SUFFIXES


def extract_stem(normalized_name: str) -> str:
    """Extract a canonical brand stem from a normalized name."""
    text = re.sub(r"^THE\s+", "", normalized_name).strip()
    tokens = text.split()
    
    clean_tokens = []
    for idx, t in enumerate(tokens):
        # Drop legal-form and trade-descriptor suffixes. Structure markers
        # (ENTERPRISES, GROUP, HOLDINGS, ...) stay: they distinguish brands.
        if t in _STEM_DROPPED_SUFFIXES:
            continue
        # Drop pure digit tokens unless it's the leading token or from number word
        if t.isdigit():
            if idx == 0 or t in _NUMBER_WORD_DIGITS:
                clean_tokens.append(t)
        else:
            clean_tokens.append(t)
            
    stem = " ".join(clean_tokens)
    return stem or text


def classify_dropped_token(token: str) -> str:
    """Label a token that extract_stem removed: why its removal could merge names."""
    if token.isdigit():
        return "store_number"
    for label, members in _SUFFIX_CLASSES.items():
        if token in members:
            return label
    # Unreachable for tokens extract_stem actually drops -- the import-time
    # assertion above guarantees the three classes cover _CORPORATE_SUFFIXES,
    # and the only other thing extract_stem drops is digits.
    raise ValueError(f"not a token extract_stem drops: {token!r}")


def dropped_stem_tokens(normalized_name: str) -> list[str]:
    """Tokens extract_stem discards from `normalized_name`, in order.

    Mirrors extract_stem's loop. tests/test_merge_evidence.py pins the two against each other over
    a corpus so this cannot drift silently.

    Returns [] when extract_stem falls back to the full text (every token
    dropped), because in that case nothing was actually removed from the stem.
    """
    text = re.sub(r"^THE\s+", "", normalized_name).strip()
    tokens = text.split()

    kept, dropped = [], []
    for idx, t in enumerate(tokens):
        if t in _STEM_DROPPED_SUFFIXES:
            dropped.append(t)
        elif t.isdigit() and not (idx == 0 or t in _NUMBER_WORD_DIGITS):
            dropped.append(t)
        else:
            kept.append(t)

    return dropped if kept else []


def _token_joins(tokens: set[str]) -> set[str]:
    """Space-free joins of `tokens` in every order (orders capped at 4 tokens)."""
    ordered = sorted(tokens)
    if len(ordered) > 4:
        return {"".join(ordered)}
    return {"".join(p) for p in permutations(ordered)}


def _distinctive_forms_close(seed_dist: set[str], cand_dist: set[str]) -> bool:
    """True when some distinctive token or space-free join on one side scores
    fuzz.ratio >= 80 against one on the other side."""
    seed_forms = seed_dist | _token_joins(seed_dist)
    cand_forms = cand_dist | _token_joins(cand_dist)
    return max(fuzz.ratio(a, b) for a in seed_forms for b in cand_forms) >= 80


def get_distinctive_tokens(normalized_name: str, generic_set: set[str]) -> set[str]:
    """Extract non-generic, non-store-number tokens from a normalized name."""
    tokens = normalized_name.split()
    distinctive = set()
    for idx, token in enumerate(tokens):
        if token in _GENERIC_WORDS or token in generic_set:
            continue
        if token.isdigit():
            if idx == 0 or token in _NUMBER_WORD_DIGITS:
                distinctive.add(token)
        else:
            distinctive.add(token)
    return distinctive


def compute_corpus_generic_tokens(
    normalized_names: list[str],
    min_count: int = 4,
    lead_frac_floor: float = 0.95,
    diversity_ratio_ceiling: float = 0.35,
) -> set[str]:
    """Compute tokens that behave like generic vocabulary rather than brand evidence.

    A flat "appears in >= min_count unique names" test conflates FREQUENT with
    GENERIC: a token that recurs because it names one popular brand (e.g. "CVS",
    appearing in "CVS", "CVS PHARMACY", "the CVS on 14th") is exactly as frequent
    as a token that recurs because it is shared vocabulary across many unrelated
    businesses (e.g. "PARKING", "CONSULTING"). Frequency alone can't tell them
    apart, and a proportional/percentage-of-corpus threshold doesn't help either
    -- a rare-ish brand and a rare-ish generic noun can have the same share.

    Two cheap, corpus-relative signals do distinguish them, and are combined here:

      1. Leading-token fraction: brand names are usually STATED FIRST ("CVS
         Pharmacy", "Starbucks coffee"). Generic industry/descriptor nouns more
         often trail a distinctive business name ("Bob's GRILL", "ABC TOWING").
         A token that is consistently the first token of the names containing it
         is behaving like a brand.

      2. Co-occurrence diversity: a token that co-occurs with many DIFFERENT
         other distinctive tokens is being shared across many unrelated
         businesses -- that's what makes it generic vocabulary. A token whose
         co-occurring words are narrow/repetitive (mostly static filler like
         "PHARMACY"/"THE"/"ON", digits, or nothing at all) is really just one
         brand's own name recurring with minor variation.

    A token only stays classified as corpus-generic if it fails at least one of
    these brand-like signals (low leading-fraction, or high co-occurrence
    diversity relative to its own frequency). This is a general statistical
    rule -- it does not name or special-case any specific token/brand.
    """
    unique_names = set(normalized_names)
    token_counts: dict[str, int] = Counter()
    token_to_names: dict[str, set[str]] = defaultdict(set)
    for name in unique_names:
        for token in set(name.split()):
            token_counts[token] += 1
            token_to_names[token].add(name)

    def leading_tokens(name: str) -> list[str]:
        # Mirrors extract_stem's leading-"THE" strip so "the CVS on 14th" counts
        # CVS as leading, not "THE".
        toks = name.split()
        if toks and toks[0] == "THE":
            return toks[1:]
        return toks

    generic = set()
    for token, count in token_counts.items():
        if count < min_count or token.isdigit():
            continue

        names_with_token = token_to_names[token]

        lead_count = sum(
            1 for n in names_with_token
            if (lt := leading_tokens(n)) and lt[0] == token
        )
        lead_frac = lead_count / len(names_with_token)

        co_occurring: set[str] = set()
        for n in names_with_token:
            for t in n.split():
                if t == token or t in _GENERIC_WORDS or t.isdigit():
                    continue
                co_occurring.add(t)
        diversity_ratio = len(co_occurring) / count

        brand_like = lead_frac >= lead_frac_floor and diversity_ratio <= diversity_ratio_ceiling
        if not brand_like:
            generic.add(token)
    return generic


def address_relation(seed_addrs: set[str], cand_addrs: set[str]) -> str:
    """Whether two stems' addresses conflict, when the question has an answer.

    Three-valued, not boolean, because Stage 0a compares *stems* while addresses
    live on *records* and one stem maps to many. "Do the addresses conflict" has
    no answer until an aggregation is chosen, and both obvious choices are
    wrong: any-difference-is-conflict fires on every legitimate chain merge (a
    real chain has many addresses by definition), and all-must-agree is the same
    rule stated backwards. The signal is only informative single-location
    against single-location -- the MARIA'S CAFE shape, two unrelated businesses
    sharing a name. Anywhere else, address carries no evidence about the merge,
    and saying so beats manufacturing a boolean.
    """
    if not seed_addrs or not cand_addrs:
        return "not_applicable"
    if len(seed_addrs) >= 2 or len(cand_addrs) >= 2:
        return "not_applicable"
    return "compatible" if seed_addrs == cand_addrs else "conflict"


# Words that place a business rather than name it. Two single-location stems
# that differ only by these ("EL CAMINO" / "EL CAMINO DC") are separate
# registrations, not a chain variant; a chain stem ("SUBWAY" / "SUBWAY DC")
# has several addresses and never reaches this test.
_LOCATION_QUALIFIER_WORDS = frozenset({"DC", "WASHINGTON"}) | _STATE_NAME_WORDS


def structural_veto_reason(seed: str, cand: str, containment_only: bool, addr_relation: str) -> str | None:
    """Why a score-gated Stage 0a merge should be proposed rather than applied.

    Both shapes clear the floor by a wide margin, so the margin veto misses them.

      containment_not_prefix  WRatio alone carried the pair, and the shorter
                              stem is not the leading tokens of the longer
                              ("ARAMARK ENTERTAINMENT" inside "STAND 201-
                              ARAMARK ENTERTAINMENT"). WRatio scores any
                              containment 90; a brand is stated first.
      location_qualifier_only the stems differ only by a place word and each
                              has exactly one address.
    """
    seed_toks, cand_toks = seed.split(), cand.split()
    shorter, longer = sorted((seed_toks, cand_toks), key=len)
    if containment_only and longer[:len(shorter)] != shorter:
        return "containment_not_prefix"
    diff = set(seed_toks) ^ set(cand_toks)
    if diff and diff <= _LOCATION_QUALIFIER_WORDS and addr_relation != "not_applicable":
        return "location_qualifier_only"
    return None


def cluster_records(
    records: list[dict],
    wratio_floor: float = 85.0,
    min_shared_trigrams: int = 2,
    *,
    merge_log: list[dict] | None = None,
    veto_margin: float | None = 4.0,
    merge_decisions: dict | None = None,
    pending_merges: list[dict] | None = None,
) -> list[dict]:
    """Cluster raw complaint records into Brand Clusters (Stage 0a) and Location Sub-Clusters (Stage 0b).

    `merge_log`, when a list is passed, receives one evidence dict per applied
    Stage 0a merge; it is pure instrumentation and changes no assignment. See
    docs/tasks/TASK_INSTR1_merge_evidence.md for the record schemas.

    `veto_margin` demotes a score-gated merge from *applied* to *proposed* when
    its winning score cleared `wratio_floor` by no more than this margin. The
    two stems stay in separate brand clusters and the pair is appended to
    `pending_merges` for human review. `None` disables the veto and restores
    pre-veto behavior exactly.

    Measured on data/eval/cluster_labels_v1.csv at the 4.0 default: catches 33
    of the 39 wrong admissions while touching 2 of the 72 correct ones, taking
    wrong-merge 0.95% -> 0.47% and count-exact 89.11% -> 98.03% at a cost of
    missed-merge 0.32% -> 0.98%. It does NOT reach zero wrong merges -- see
    EVAL_ARCHIVE.md, "Investigation notes -- Stage 0a merge evidence".

    `merge_decisions` is the reviewer's answer coming back
    (src/brand_merge_decisions.py): APPROVED applies a vetoed merge anyway,
    REJECTED blocks a merge the veto would otherwise have allowed. Absent a
    decision the pair stays vetoed, which is the safe direction here.
    """
    if not records:
        return []

    # Step 1: Pre-process names and addresses deterministically
    processed_records = []
    normalized_names = []
    
    for rec in records:
        raw_name = str(rec.get("entered_name", "") or "")
        raw_addr = str(rec.get("entered_address", "") or "")
        
        # Alias expansion + name normalization
        expanded_name = expand_business_alias(raw_name)
        norm_name = normalize_name(expanded_name)
        stem_name = extract_stem(norm_name)
        
        # Address parsing + standardization
        parsed_addr = parse_address(raw_addr)
        std_addr = standardize_address(parsed_addr)
        is_blank_addr = not raw_addr.strip() or "[ADDRESS PARSE UNCERTAIN]" in std_addr or parsed_addr.get("error") == "empty_input"
        
        item = {
            **rec,
            "expanded_name": expanded_name,
            "normalized_name": norm_name,
            "stem_name": stem_name,
            "parsed_address": parsed_addr,
            "standardized_address": std_addr,
            "is_blank_addr": is_blank_addr,
        }
        processed_records.append(item)
        normalized_names.append(norm_name)

    # Step 2: Compute corpus generic tokens
    corpus_generic = compute_corpus_generic_tokens(normalized_names, min_count=4)
    all_generic = _GENERIC_WORDS | corpus_generic

    # Step 3: Build distinct stem metadata
    #
    # This loop is also merge site 1. When two different normalized names
    # produce the same stem they become ONE key here and are thereafter the
    # same entity to the rest of Stage 0a -- no score, no candidate loop, no
    # threshold. "ACME HOLDINGS"/"ACME" (wrong) and "CVS PHARMACY"/"CVS"
    # (right) collapse by the identical mechanism, so the evidence is recorded
    # rather than the outcome judged.
    # Addresses also feed the structural veto, so they are always collected;
    # contributing names only by the log's site 1 pass.
    stem_counts = Counter()
    stem_contributors: dict[str, set[str]] = defaultdict(set) if merge_log is not None else {}
    stem_addresses: dict[str, set[str]] = defaultdict(set)
    for item in processed_records:
        stem_counts[item["stem_name"]] += 1
        if merge_log is not None:
            stem_contributors[item["stem_name"]].add(item["normalized_name"])
        if not item["is_blank_addr"]:
            stem_addresses[item["stem_name"]].add(item["standardized_address"])

    if merge_log is not None:
        for stem in sorted(stem_contributors):
            names = stem_contributors[stem]
            if len(names) < 2:
                continue  # single contributing name: nothing collapsed
            dropped = {t for n in names for t in dropped_stem_tokens(n)}
            merge_log.append({
                "site": "stem_collapse",
                "stem": stem,
                "contributing_names": sorted(names),
                "dropped_tokens": sorted(dropped),
                "dropped_classes": sorted({classify_dropped_token(t) for t in dropped}),
                "record_count": stem_counts[stem],
            })

    distinct_stems = list(stem_counts.keys())
    
    # Sort seeds deterministically: frequency (desc), length (desc), alphabet (asc)
    distinct_stems.sort(key=lambda s: (-stem_counts[s], -len(s), s))
    
    stem_trigrams: dict[str, set[str]] = {}
    stem_distinctive: dict[str, set[str]] = {}
    trigram_index: dict[str, set[str]] = defaultdict(set)
    
    for stem in distinct_stems:
        t_set = get_trigrams(stem)
        stem_trigrams[stem] = t_set
        for tri in t_set:
            trigram_index[tri].add(stem)
        stem_distinctive[stem] = get_distinctive_tokens(stem, all_generic)

    # Step 4: Stage 0a — Brand Clustering (Centroid Admission on Stems)
    stem_to_brand: dict[str, str] = {}
    
    for seed in distinct_stems:
        if seed in stem_to_brand:
            continue

        seed_dist = stem_distinctive[seed]
        seed_compact = re.sub(r"\s+", "", seed)
        
        # Rule 4b: If seed stem has no distinctive tokens AND seed has < 4 chars, isolated cluster
        if not seed_dist and len(seed_compact) < 4:
            brand_id = f"BRAND_{seed}" if seed else "BRAND_EMPTY"
            stem_to_brand[seed] = brand_id
            continue

        # Create brand cluster with seed
        brand_id = f"BRAND_{seed}"
        stem_to_brand[seed] = brand_id
        
        # Find candidates via trigram index
        seed_tris = stem_trigrams[seed]
        candidate_counts = Counter()
        for tri in seed_tris:
            for cand in trigram_index[tri]:
                candidate_counts[cand] += 1
                
        for cand, shared_tri_count in candidate_counts.items():
            if cand in stem_to_brand:
                continue
            cand_compact = re.sub(r"\s+", "", cand)
            
            # A 3-char stem produces exactly one trigram, so a flat min_shared_trigrams
            # of 2 is unsatisfiable for short brand names (e.g. "CVS") -- they could
            # never acquire a merge candidate. Scale the requirement down to the
            # shorter of the two stems' available trigram counts.
            required_tri = min(min_shared_trigrams, len(seed_tris), len(stem_trigrams[cand]))
            if len(seed_compact) >= 3 and len(cand_compact) >= 3 and shared_tri_count < required_tri:
                continue
                
            cand_dist = stem_distinctive[cand]
            
            # Rule 4b: Check for generic street name collision
            if not seed_dist and not cand_dist:
                continue

            # Must share at least one distinctive token OR have high space-collapsed similarity
            compact_sim = fuzz.ratio(seed_compact, cand_compact)
            shared_distinctive = bool(seed_dist & cand_dist)

            # Concatenation case: "WHOLE FOODS" vs "WHOLEFOODS MARKET" shares no
            # distinctive token (one side merges two words into one) and its
            # compact_sim falls short of 85. When one compact form is a strict
            # prefix of the other, treat the precondition as satisfied too --
            # gated by a 5-char floor on the shorter side so short fragments like
            # "EL" can't prefix-match into "ELCAMINO".
            shorter, longer = sorted((seed_compact, cand_compact), key=len)
            is_prefix_match = (
                shorter != longer
                and longer.startswith(shorter)
                and len(shorter) >= 5
            )

            if not shared_distinctive and not is_prefix_match and compact_sim < 85:
                continue

            # Block pairs like KDX ENTERPRISES / JK ENTERPRISES that were
            # admitted via compact_sim alone: with no shared distinctive token
            # and no prefix relation, the distinctive tokens must still be close.
            # Split-word variants pass (STUBHUB vs STUB HUB): the guard is
            # judged on tokens and on space-free joins of each side's tokens, so
            # STUBHUB and SUTBHUB both pass against {STUB, HUB}. KDX/JK and
            # HAKI/HARIKA have no such join and stay blocked.
            if (
                not shared_distinctive
                and not is_prefix_match
                and seed_dist
                and cand_dist
                and not _distinctive_forms_close(seed_dist, cand_dist)
            ):
                continue

            # Strict score check on stems. Consults ratio (exact-order similarity),
            # token_sort_ratio (order-insensitive similarity), and WRatio (which adds
            # partial-ratio / partial-token-sort logic, so "BRAND" vs "BRAND <descriptor>"
            # containment cases score highly even though neither of the first two catches
            # them). wratio_floor gates the max of all three.
            sort_score = fuzz.token_sort_ratio(seed, cand)
            ratio_score = fuzz.ratio(seed, cand)
            w_score = fuzz.WRatio(seed, cand)

            if max(sort_score, ratio_score, compact_sim, w_score) >= wratio_floor:
                max_score = max(sort_score, ratio_score, compact_sim, w_score)
                margin = max_score - wratio_floor

                # The merge veto. A score that cleared the floor by a hair is
                # the shape that separates the wrong merges from the right ones
                # on this data -- far better than any of the score-vector
                # signals, which fire on the ordinary correct chain merge too
                # (EVAL_ARCHIVE.md, "Investigation notes -- Stage 0a merge evidence").
                # A vetoed pair is not split for good: it is PROPOSED, and a
                # reviewer's APPROVED brings it back on the next run.
                decision = (merge_decisions or {}).get(merge_key(seed, cand))
                containment_only = (
                    w_score >= wratio_floor
                    and ratio_score < wratio_floor
                    and sort_score < wratio_floor
                    and compact_sim < wratio_floor
                )
                addr_rel = address_relation(
                    stem_addresses.get(seed, set()), stem_addresses.get(cand, set())
                )
                structural = (
                    structural_veto_reason(seed, cand, containment_only, addr_rel)
                    if veto_margin is not None else None
                )
                veto = (
                    decision == "REJECTED"
                    or (veto_margin is not None
                        and (margin <= veto_margin or structural)
                        and decision != "APPROVED")
                )

                if veto:
                    # `continue` rather than reserving the stem: it stays
                    # eligible to seed its own cluster and to be offered to a
                    # later seed, where it faces this same veto on that pair's
                    # own margin. Nothing is silently absorbed by the fallback.
                    if pending_merges is not None:
                        pending_merges.append({
                            "seed_stem": seed,
                            "cand_stem": cand,
                            "would_have_joined": brand_id,
                            "max_score": max_score,
                            "margin": margin,
                            "ratio": ratio_score,
                            "token_sort": sort_score,
                            "compact_sim": compact_sim,
                            "wratio": w_score,
                            "shared_distinctive": sorted(seed_dist & cand_dist),
                            "address_relation": addr_rel,
                            "seed_record_count": stem_counts[seed],
                            "cand_record_count": stem_counts[cand],
                            "reason": ("reviewer_rejected" if decision == "REJECTED"
                                       else "low_margin" if margin <= veto_margin
                                       else structural),
                        })
                    continue

                stem_to_brand[cand] = brand_id

                # Merge site 2: two DIFFERENT stems joined by score. A pair
                # reaching here has by definition not collapsed at site 1, so
                # suffix evidence belongs to site 1 records only. Rejected
                # candidates are deliberately not logged -- see the brief.
                if merge_log is not None:
                    via = [
                        arm for arm, holds in (
                            ("shared_distinctive", shared_distinctive),
                            ("prefix_match", is_prefix_match),
                            ("compact_sim", compact_sim >= 85),
                        ) if holds
                    ]
                    scores = {
                        "ratio": ratio_score,
                        "token_sort": sort_score,
                        "compact_sim": compact_sim,
                        "wratio": w_score,
                    }
                    merge_log.append({
                        "site": "candidate_admission",
                        "seed_stem": seed,
                        "cand_stem": cand,
                        "brand_id": brand_id,
                        **scores,
                        "max_score": max_score,
                        "margin": margin,
                        "shared_distinctive": sorted(seed_dist & cand_dist),
                        "precondition_via": "|".join(via),
                        "carried_by": sorted(k for k, v in scores.items() if v >= wratio_floor),
                        # True exactly when WRatio's partial/containment logic
                        # alone carried the merge. Fires on STARBUCKS COFFEE
                        # (a merge we want) as well as T-MOBILE LEASING (one we
                        # do not) -- it marks the band, it does not judge it.
                        "containment_only": containment_only,
                        "address_relation": addr_rel,
                        "seed_record_count": stem_counts[seed],
                        "cand_record_count": stem_counts[cand],
                    })

    # Fallback for any unassigned stems
    for stem in distinct_stems:
        if stem not in stem_to_brand:
            stem_to_brand[stem] = f"BRAND_{stem}" if stem else "BRAND_EMPTY"

    # Step 5: Assign Stage 0a Brand Clusters to records
    brand_members: dict[str, list[dict]] = defaultdict(list)
    for item in processed_records:
        b_id = stem_to_brand[item["stem_name"]]
        item["brand_cluster"] = b_id
        brand_members[b_id].append(item)

    # Step 6: Stage 0b — Location Sub-Clustering
    results = []
    
    for b_id, members in brand_members.items():
        loc_subclusters: dict[str, list[dict]] = defaultdict(list)
        blank_members: list[dict] = []
        
        for m in members:
            if m["is_blank_addr"]:
                blank_members.append(m)
            else:
                loc_subclusters[m["standardized_address"]].append(m)
                
        # A row whose own address will not parse carries no location evidence,
        # so it never joins a sub-cluster keyed by someone else's address --
        # not even when the brand has exactly one known location, which this
        # used to treat as a safe inference. It is not safe: the row then
        # resolves to nothing on its own, the spot check (pipeline.py:558-597)
        # reads "could not answer" as "disagrees", and the disagreement guard
        # blanks entity_id for EVERY member of the sub-cluster -- including the
        # row that did have an address and had resolved correctly. That cost
        # two of the five Tier A sets a correct HIGH each; see EVAL_ARCHIVE.md,
        # "Investigation notes -- path agreement".
        #
        # is_blank_addr (line ~216) is broader than "empty string": it also
        # covers disjunctive addresses ("701 Monroe St or 1914 14th St NW"),
        # which standardize with an [ADDRESS PARSE UNCERTAIN] marker and which
        # disambiguate_by_address refuses outright for the same reason.
        if blank_members:
            loc_subclusters["UNKNOWN"].extend(blank_members)
                
        for loc_key, sub_members in loc_subclusters.items():
            for m in sub_members:
                m["sub_cluster"] = loc_key
                results.append(m)

    # Sort output deterministically by original row_id order
    row_order = {rec.get("row_id"): idx for idx, rec in enumerate(records)}
    results.sort(key=lambda r: row_order.get(r.get("row_id"), 0))
    
    return results
