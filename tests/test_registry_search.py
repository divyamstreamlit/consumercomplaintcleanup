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
