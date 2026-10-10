"""The batch review page lists the Stage 0a merges the veto holds, read-only.

The veto proposes narrow-margin merges to pending_merges, and until this page
existed only scripts/build_brand_merge_review_queue.py showed them. These
tests pin the helper that feeds the expander and the expander itself.
"""

import pytest

from ui.data import held_brand_merges

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover
    AppTest = None

# Same pair as tests/test_merge_veto.py HAKI: margin 1.67, held as low_margin.
STARBUCKS_CSV = b"""complaint_id,entered_business_name,entered_address
C1,Starbucks Coffee,1200 14th St NW
C2,Starbucks Cafe,800 Rhode Island Ave NE
"""

# Same brand twice at one address: a correct merge, nothing held.
SAME_BRAND_CSV = b"""complaint_id,entered_business_name,entered_address
C1,Starbucks,1200 14th St NW
C2,Starbucks,1200 14th St NW
"""


def test_held_pair_reports_rule_and_both_sides_names_and_addresses():
    held = held_brand_merges(STARBUCKS_CSV, "starbucks.csv", "missing")

    assert len(held) == 1
    item = held[0]
    assert item["rule"] == "low_margin"
    assert item["margin"] == pytest.approx(1.67, abs=0.01)
    sides = {tuple(item["names_a"]), tuple(item["names_b"])}
    assert sides == {("Starbucks Coffee",), ("Starbucks Cafe",)}
    assert {tuple(item["addresses_a"]), tuple(item["addresses_b"])} == {
        ("1200 14th St NW",), ("800 Rhode Island Ave NE",),
    }


def test_file_with_no_held_merge_returns_nothing():
    assert held_brand_merges(SAME_BRAND_CSV, "same.csv", "missing") == []


@pytest.mark.skipif(AppTest is None, reason="streamlit.testing.v1.AppTest is not available")
def test_batch_page_shows_held_merges_in_a_read_only_expander():
    at = AppTest.from_file("app.py", default_timeout=180)
    at.run()
    at.sidebar.radio[0].set_value("Review a batch")
    at.run()
    at.sidebar.file_uploader[0].set_value(("starbucks.csv", STARBUCKS_CSV, "text/csv"))
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    assert "Proposed merges held for review" in [e.label for e in at.expander]
    # The held-merge table renders before the export table, so it is index 0.
    frame = at.dataframe[0].value
    assert "Starbucks Coffee" in frame.to_string()
    assert "Name score cleared the match floor" in frame.to_string()
