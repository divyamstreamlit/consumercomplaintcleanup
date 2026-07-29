"""Tests for app.py's manual-search fallback (Review a batch -> "None of
these — let me search"). Regression coverage for a NameError: app.py called
normalize_name() without importing it, invisible until a reviewer actually
used this control since no test exercised it."""

import app


def test_registry_choices_runs_without_nameerror():
    choices = app.registry_choices(app.REFERENCE_PATH)
    assert choices
    assert all(isinstance(v, str) for v in choices.values())


def test_search_registry_runs_without_nameerror():
    hits = app.search_registry("CVS", limit=5)
    assert hits
    entity_id, registered_name, address_line1, score = hits[0]
    assert entity_id
    assert score > 0


def test_search_registry_blank_query_returns_empty():
    assert app.search_registry("") == []
