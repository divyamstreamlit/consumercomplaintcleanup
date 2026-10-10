"""A pinned generic list keeps a refresh from flipping a word silently (C030)."""

import json
import warnings

import pandas as pd
import pytest

import src.clean_names as cn
from scripts.pin_generic_tokens import build_pin


def _doc_freq(counts, digest="h1"):
    d = cn.DocFreq(counts)
    d.names_hash = digest
    return d


def test_known_word_keeps_its_status_until_accepted():
    previous = {"generic": [], "counts": {"TAX": 14}}
    pin, crossings = build_pin(_doc_freq({"TAX": 15, "NEWWORD": 20}), previous)
    assert "TAX" not in pin["generic"] and "NEWWORD" in pin["generic"]
    assert crossings == [("TAX", 14, 15, True)]
    accepted, _ = build_pin(_doc_freq({"TAX": 15}), previous, accept={"TAX"})
    assert "TAX" in accepted["generic"]


def test_pin_decides_only_for_the_registry_it_was_written_for(tmp_path, monkeypatch):
    path = tmp_path / "pin.json"
    path.write_text(json.dumps({"names_hash": "h1", "generic": [], "counts": {"TAX": 14}}))
    monkeypatch.setattr(cn, "GENERIC_PIN_PATH", str(path))
    monkeypatch.setattr(cn.load_generic_pin, "__defaults__", (str(path),))
    pinned = _doc_freq({"TAX": 15})
    pinned.pinned = cn.load_generic_pin("h1")
    assert not cn.is_generic_token("TAX", pinned)
    assert cn.load_generic_pin("other") is None
    assert cn.is_generic_token("TAX", _doc_freq({"TAX": 15}))  # no pin: count rule


def test_shipped_registry_carries_its_pin():
    frame = pd.read_csv("data/reference/dc_businesses.csv", dtype=str, keep_default_na=False)
    assert cn.token_document_frequency(frame).pinned is not None


def _write_pin(tmp_path, names_hash="h1"):
    path = tmp_path / "pin.json"
    path.write_text(json.dumps({"names_hash": names_hash, "generic": [], "counts": {"TAX": 14}}))
    return str(path)


def test_matching_pin_loads_silently(tmp_path):
    path = _write_pin(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert cn.load_generic_pin("h1", path) is not None


def test_stale_pin_warns_and_names_file_and_repin_command(tmp_path):
    path = _write_pin(tmp_path)
    with pytest.warns(UserWarning, match="generic-word pin is off") as caught:
        assert cn.load_generic_pin("other", path) is None
    message = str(caught[0].message)
    assert path in message
    assert "scripts/pin_generic_tokens.py" in message and "--write" in message


def test_refreshed_registry_warns_and_keeps_count_rule(tmp_path, monkeypatch):
    path = _write_pin(tmp_path)
    monkeypatch.setattr(cn.load_generic_pin, "__defaults__", (path,))
    # Distinct letter suffixes: store numbers are stripped, so "ACME TAX 1".."ACME TAX 15" would be one name.
    frame = pd.DataFrame({"registered_name": [f"ACME TAX OFFICE{chr(65 + i)}" for i in range(15)]})
    with pytest.warns(UserWarning, match="generic-word pin is off"):
        doc_freq = cn.token_document_frequency(frame)
    assert doc_freq.pinned is None
    assert cn.is_generic_token("TAX", doc_freq)  # count rule, unreviewed: the warning is the signal


def test_installed_pin_matches_the_installed_registry():
    """A registry refresh must ship with a re-pin. Without one the pin silently
    switches off and the count rule decides generic words; this test turns that
    into a red gate (pytest, pre-push) naming the command to run."""
    reference = pd.read_csv("data/reference/dc_businesses.csv", dtype=str).fillna("")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", cn.GenericPinStaleWarning)
        counts = cn.token_document_frequency(reference)
    with open(cn.GENERIC_PIN_PATH) as fh:
        pinned = json.load(fh)["names_hash"]
    assert pinned == counts.names_hash, (
        f"{cn.GENERIC_PIN_PATH} is pinned for {pinned} but data/reference/dc_businesses.csv "
        f"hashes to {counts.names_hash}. Review crossings, then re-pin with: PYTHONPATH=. "
        ".venv/bin/python scripts/pin_generic_tokens.py --reference data/reference/dc_businesses.csv --write"
    )
