"""A pinned generic list keeps a refresh from flipping a word silently (C030)."""

import json

import pandas as pd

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
