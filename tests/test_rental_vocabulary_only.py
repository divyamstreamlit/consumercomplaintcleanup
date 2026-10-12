"""R14a: a rental complaint cannot match a registry row on rental words alone.

TENANT-1 measured T015 ("my landlord" at 4555 MacArthur Blvd NW) reaching
MEDIUM on a registered "... LANDLORD LLC" one street number away: the word was
rare in the registry, the street matched, and the rental-name guard in
``junk_floor`` could not run because an entity was already assigned.
"""

from types import SimpleNamespace

import pandas as pd

from src import decision as dec
from src.decision import Decision
from src.pipeline import process_complaints


def _evidence(entered, registered, *, exact=False, rental=True):
    ref = SimpleNamespace(registered_name=registered)
    return SimpleNamespace(
        row=SimpleNamespace(entered_business_name=entered),
        ctx=SimpleNamespace(reference_by_id={"E1": ref}),
        residential_rental=rental,
        exact_name_identity=exact,
        entered_name=entered.upper(),
        entered_address="ENTERED ADDRESS",
    )


def _resolved():
    return Decision("E1", None, "REGISTERED", "ADDR", "MEDIUM", "house_number_mismatch")


def test_rental_word_alone_withdraws_the_entity():
    d = dec.rental_vocabulary_only(_resolved(), _evidence("my landlord", "4865 MACARTHUR LANDLORD LLC."))
    assert (d.entity_id, d.suggested_entity_id, d.confidence) == (None, None, "NO_MATCH")
    assert d.resolution_note == "rental_vocabulary_only"


def test_a_shared_brand_word_keeps_the_match():
    """Ablation: dropping the subset test would withdraw this row too."""
    d = dec.rental_vocabulary_only(_resolved(), _evidence("Skyline landlord", "SKYLINE LANDLORD LLC"))
    assert (d.entity_id, d.confidence) == ("E1", "MEDIUM")


def test_exact_name_identity_keeps_the_match():
    d = dec.rental_vocabulary_only(
        _resolved(), _evidence("Landlord Tenant Services", "LANDLORD TENANT SERVICES", exact=True))
    assert d.entity_id == "E1"


def test_a_non_rental_name_is_untouched():
    d = dec.rental_vocabulary_only(_resolved(), _evidence("Landlord Pizza", "LANDLORD PIZZA", rental=False))
    assert d.entity_id == "E1"


def test_t015_shape_end_to_end():
    reference = pd.DataFrame([{
        "entity_id": "E1", "registered_name": "4865 MACARTHUR LANDLORD LLC.",
        "address_line1": "4865 MACARTHUR BLVD NW", "city": "WASHINGTON", "state": "DC",
        "zip": "20007", "business_type": "LLC",
    }] + [{
        "entity_id": f"F{i}", "registered_name": f"FILLER{i} SHOP", "address_line1": f"{i} K ST NW",
        "city": "WASHINGTON", "state": "DC", "zip": "20001", "business_type": "LLC",
    } for i in range(1, 30)])
    complaints = pd.DataFrame([{
        "complaint_id": "T015", "entered_business_name": "my landlord",
        "entered_address": "4555 MacArthur Blvd NW",
    }])
    out = process_complaints(complaints, reference, mapping_path="/nonexistent.csv")
    assert out.loc[0, "confidence"] == "NO_MATCH"
    assert pd.isna(out.loc[0, "entity_id"])
