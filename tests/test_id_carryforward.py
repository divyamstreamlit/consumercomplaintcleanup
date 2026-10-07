"""Registry ids survive a refreshed source file: src/id_carryforward.py."""

import pandas as pd

from src.id_carryforward import carry_forward


def _prev(*rows):
    return pd.DataFrame(rows, columns=["entity_id", "certification", "mar_id", "registered_name", "address_line1"])


def _cur(*rows):
    return pd.DataFrame(rows, columns=["certification", "mar_id", "registered_name", "address_line1"])


def _methods(report):
    return dict(zip(report["entity_id"], report["method"]))


def test_certification_keeps_the_id_through_a_rebrand():
    ids, report = carry_forward(_prev(("D1", "LS1", "10", "BPM Bi Inc.", "1025 1ST ST SE")),
                                _cur(("LS1", "10", "Cognistra Labs Inc.", "1025 1ST ST SE")), "D")
    assert ids == ["D1"] and _methods(report)["D1"] == "certification"


def test_name_and_address_keep_the_id_when_renewal_issues_a_new_number():
    ids, report = carry_forward(_prev(("D1", "LSZ11248082026", "", "Acme LLC", "1 A ST NW")),
                                _cur(("LSZ26001082029", "", "ACME LLC", "1  A ST NW")), "D")
    assert ids == ["D1"] and _methods(report)["D1"] == "name_address"


def test_mar_point_needs_a_near_identical_name():
    previous = _prev(("D1", "A", "77", "Neo LLC", "1140 3RD ST NE"),
                     ("D2", "B", "88", "Precise Solutions LLC", "100 M ST SE"))
    current = _cur(("X", "77", "James Oren LLC", "1140 3RD ST NE"),       # tower neighbour
                   ("Y", "88", "Precise Solutions, L.L.C.", "100 M ST SE STE 651"))
    ids, report = carry_forward(previous, current, "D")
    assert ids[0] not in ("D1", "D2") and ids[1] == "D2"
    assert _methods(report)["D2"] == "mar_name" and _methods(report)["D1"] == "retired"


def test_moved_business_keeps_its_id_only_when_its_name_is_unique():
    previous = _prev(("D1", "A", "", "Sapphire LLC", "10 G ST NE"),
                     ("D2", "B", "", "Twin LLC", "1 A ST NW"), ("D3", "C", "", "Twin LLC", "2 B ST NW"))
    current = _cur(("X", "", "Sapphire LLC", "1100 15TH ST NW"), ("Y", "", "Twin LLC", "3 C ST NW"))
    ids, _ = carry_forward(previous, current, "D")
    assert ids[0] == "D1" and ids[1] not in ("D2", "D3")


def test_every_previous_id_is_used_at_most_once():
    previous = _prev(("D1", "LS1", "", "Acme LLC", "1 A ST NW"))
    current = _cur(("LS1", "", "Acme LLC", "1 A ST NW"), ("LS2", "", "Acme LLC", "1 A ST NW"))
    ids, _ = carry_forward(previous, current, "D")
    assert ids[0] == "D1" and ids[1] != "D1" and len(set(ids)) == 2
