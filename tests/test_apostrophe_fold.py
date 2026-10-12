"""A typed possessive reaches a registry name filed without its apostrophe.

Step 4 (Gregory's Coffee demo): the registry holds GREGORYS COFFEE, and
suggestion retrieval kept the apostrophe in a typed "Gregory's", so the typed name
never equalled the registry token. At an address with no registry match the
typed spellings returned different suggestions: three GREGORYS COFFEE rows for
"Gregorys Coffee", three Gregory-person rows for "Gregory's Coffee".
"""
import warnings
from pathlib import Path

import pandas as pd
import pytest

from src.suggestions import _fuse_unfiled_apostrophes
from src.pipeline import build_reference_indexes, process_complaints

EXPIRED = Path("data/reference/dc_businesses_expired.csv")


def test_fuse_only_when_the_registry_files_the_fused_token():
    doc_freq = {"GREGORYS": 4, "COFFEE": 9, "JOE'S": 5, "JOES": 1}
    assert _fuse_unfiled_apostrophes("Gregory's Coffee", doc_freq) == "GREGORYS COFFEE"
    assert _fuse_unfiled_apostrophes("Gregory\u2019s Coffee", doc_freq) == "GREGORYS COFFEE"
    # The registry files JOE'S with its apostrophe, so it keeps it.
    assert _fuse_unfiled_apostrophes("Trader Joe's", doc_freq) == "TRADER JOE'S"
    # Neither spelling is filed: leave the token alone.
    assert _fuse_unfiled_apostrophes("Rita's", doc_freq) == "RITA'S"


def test_apostrophe_and_plain_spellings_give_the_same_suggestions_at_an_unmatched_address():
    if not EXPIRED.exists():
        pytest.skip("expired registry not present")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ref = pd.read_csv(EXPIRED, dtype=str, keep_default_na=False)
        indexes = build_reference_indexes(ref, mapping_path=None)
        names = ["Gregorys Coffee", "Gregory's Coffee", "Gregory’s Coffee"]
        complaints = pd.DataFrame({
            "complaint_id": range(len(names)),
            "entered_business_name": names,
            "entered_address": ["1234 Main St"] * len(names),
        })
        out = process_complaints(complaints, ref, None, **indexes)
    suggested = [tuple(out.loc[i, f"sugg_{n}_entity_id"] for n in (1, 2, 3)) for i in range(len(names))]
    assert all(ref.set_index("entity_id").loc[e, "registered_name"] == "GREGORYS COFFEE"
               for e in suggested[0]), "precondition: the plain spelling finds the coffee rows"
    assert suggested[1] == suggested[0] == suggested[2]
