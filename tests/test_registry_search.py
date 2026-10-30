"""The reviewer's manual registry search (src/registry_search.py), without Streamlit."""

import pandas as pd

from src.registry_search import normalized_name_index, search_registry_names

REGISTRY = pd.DataFrame(
    {
        "entity_id": ["B1", "B2", "B3"],
        "registered_name": ["Zanzibar Quill Bakery LLC", "Quill Hardware Inc", "Mango Tree Cafe"],
        "address_line1": ["1 A St NW", "2 B St NW", "3 C St NW"],
    }
)


def test_the_index_maps_each_entity_to_its_normalized_name():
    index = normalized_name_index(REGISTRY)
    assert set(index) == {"B1", "B2", "B3"}
    assert all(isinstance(name, str) and name for name in index.values())


def test_a_search_returns_the_best_name_first_with_its_address():
    index = normalized_name_index(REGISTRY)
    hits = search_registry_names("Zanzibar Quill Bakery", REGISTRY, index, limit=2)
    assert len(hits) == 2
    entity_id, name, address, score = hits[0]
    assert (entity_id, name, address) == ("B1", "Zanzibar Quill Bakery LLC", "1 A St NW")
    assert score >= hits[1][3]


def test_a_blank_query_finds_nothing():
    assert search_registry_names("  ", REGISTRY, normalized_name_index(REGISTRY)) == []


from src.registry_search import address_key, normalized_address_index, search_registry

STREET = pd.DataFrame(
    {
        "entity_id": ["S1", "S2", "S3", "S4"],
        "registered_name": ["Quill Books", "Mango Tree Cafe", "Quill Hardware", "Far Away Shop"],
        "address_line1": ["714 55TH STREET NE", "716 55TH ST NE", "715 HAMLIN ST NE", "9 Z ST SW"],
    }
)


def _search(name, address, limit=3):
    return search_registry(
        name, address, STREET, normalized_name_index(STREET), normalized_address_index(STREET), limit=limit
    )


def test_an_address_key_reads_long_and_short_forms_alike():
    assert address_key("714 55th Street Northeast") == address_key("714 55TH ST NE")


def test_an_address_alone_finds_the_exact_row_first():
    assert _search("", "716 55th Street NE")[0][0] == "S2"


def test_a_neighbour_on_the_same_street_beats_the_same_number_elsewhere():
    """715 55th St NE is not in the registry: 714 and 716 on that street are
    better leads than 715 on a different street."""
    top_two = {hit[0] for hit in _search("", "715 55th St NE")[:2]}
    assert top_two == {"S1", "S2"}


def test_a_name_and_an_address_together_rank_on_both():
    assert _search("Quill", "715 Hamlin St NE")[0][0] == "S3"


def test_a_name_alone_still_searches_by_name():
    assert _search("Mango Tree", "")[0][0] == "S2"
