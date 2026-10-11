"""A pinned generic list keeps a refresh from flipping a word silently (C030)."""

import json
import sys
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


# --- adoption writes the pin (recommendation A+D, docs/tasks/TASK_PIN_durability_proposal.md) ---

from scripts import build_reference_from_bbl as bbl_builder  # noqa: E402
from scripts import build_reference_from_dslbd as dslbd_builder  # noqa: E402
from scripts import eval_row  # noqa: E402
from scripts.pin_generic_tokens import repin  # noqa: E402

_COLUMNS = ["entity_id", "registered_name", "address_line1", "city", "state", "zip", "business_type"]


def _tax_rows(count):
    """`count` distinct registered names that each contain TAX."""
    return [[f"D{i:04d}", f"ACME TAX OFFICE{chr(65 + i)}", f"{i + 1} MAIN ST NW", "Washington", "DC", "20001", "x"]
            for i in range(count)]


def _registry(path, rows):
    pd.DataFrame(rows, columns=_COLUMNS).to_csv(path, index=False)
    return str(path)


def _old_pin(tmp_path, monkeypatch):
    """A pin written for other names that knows TAX at 14 and does not call it generic."""
    path = tmp_path / "pin.json"
    path.write_text(json.dumps({"names_hash": "old", "generic": [], "counts": {"TAX": 14}}))
    monkeypatch.setattr(cn, "GENERIC_PIN_PATH", str(path))
    return path


def _one_bbl_storefront(path):
    pd.DataFrame([{
        "LICENSESTATUS": "Active", "LICENSETYPE": "Business License", "LICENSESUBTYPE": "General Business",
        "PREMISEADDRESS": "3235 M ST NW, Washington, DC, 20007", "ENTITYNAME": "Zed Tax Service LLC",
        "ENTITYTRADENAME": "Zed Tax Service", "CUSTOMERNUMBER": "9001", "BUSINESSACTIVITY": "General Business",
    }]).to_csv(path, index=False)
    return str(path)


def test_repin_holds_a_crossing_and_writes_a_pin_for_the_registry(tmp_path, monkeypatch):
    path = _old_pin(tmp_path, monkeypatch)
    registry = _registry(tmp_path / "reg.csv", _tax_rows(15))
    pin, crossings = repin(registry, write=True)
    assert crossings == [("TAX", 14, 15, True)]
    written = json.loads(path.read_text())
    assert "TAX" not in written["generic"]
    assert written["names_hash"] == pin["names_hash"]
    assert cn.pin_status(pd.read_csv(registry, dtype=str)) == (pin["names_hash"], True)


def test_bbl_builder_write_leaves_a_pin_the_loader_accepts(tmp_path, monkeypatch, capsys):
    path = _old_pin(tmp_path, monkeypatch)
    registry = _registry(tmp_path / "reg.csv", _tax_rows(14))
    bbl = _one_bbl_storefront(tmp_path / "bbl.csv")
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", registry)
    monkeypatch.setattr(sys, "argv", ["build", "--input", bbl, "--write"])
    bbl_builder.main()
    output = capsys.readouterr().out
    assert "TAX: 14 -> 15" in output and "pin rewritten for names_hash" in output
    digest = cn.pin_status(pd.read_csv(registry, dtype=str))[0]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert cn.load_generic_pin(digest, str(path)) is not None


def test_dslbd_builder_write_leaves_a_pin_the_loader_accepts(tmp_path, monkeypatch, capsys):
    path = _old_pin(tmp_path, monkeypatch)
    registry = _registry(tmp_path / "reg.csv", [["B0001", "Old Shop", "1 K ST NW", "Washington", "DC", "20001", "x"]])
    source = tmp_path / "dslbd.csv"
    pd.DataFrame([{"BUSINESSNAME": f"ACME TAX OFFICE{chr(65 + i)}",
                   "ADDRESS": f"{i + 1} MAIN ST NW, Washington DC 20001",
                   "CERTIFICATIONNUMBER": f"C{i}"} for i in range(15)]).to_csv(source, index=False)
    for name, value in (("REFERENCE_PATH", registry), ("CROSSWALK_PATH", str(tmp_path / "cw.csv")),
                        ("REPORT_PATH", str(tmp_path / "rep.csv")), ("LAPSED_PATH", str(tmp_path / "lapsed.csv"))):
        monkeypatch.setattr(dslbd_builder, name, value)
    monkeypatch.setattr(sys, "argv", ["build", "--input", str(source), "--write"])
    dslbd_builder.main()
    assert "pin rewritten for names_hash" in capsys.readouterr().out
    digest = cn.pin_status(pd.read_csv(registry, dtype=str))[0]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert cn.load_generic_pin(digest, str(path)) is not None


def test_a_build_without_write_reports_crossings_and_leaves_the_pin_alone(tmp_path, monkeypatch, capsys):
    path = _old_pin(tmp_path, monkeypatch)
    before = path.read_text()
    registry = _registry(tmp_path / "reg.csv", _tax_rows(14))
    bbl = _one_bbl_storefront(tmp_path / "bbl.csv")
    monkeypatch.setattr(bbl_builder, "REFERENCE_PATH", registry)
    monkeypatch.setattr(bbl_builder, "PROPOSED_PATH", str(tmp_path / "proposed.csv"))
    monkeypatch.setattr(sys, "argv", ["build", "--input", bbl])
    bbl_builder.main()
    output = capsys.readouterr().out
    assert "TAX: 14 -> 15" in output and "held at pinned status" in output
    assert "pin rewritten" not in output
    assert path.read_text() == before


def test_eval_row_check_fails_without_a_matching_pin_and_passes_with_one(tmp_path, monkeypatch):
    path = _old_pin(tmp_path, monkeypatch)
    registry = _registry(tmp_path / "reg.csv", _tax_rows(3))
    text, on = eval_row.pin_line(registry)
    assert not on and "OFF for" in text and "scripts/pin_generic_tokens.py" in text and registry in text
    monkeypatch.setattr(eval_row, "run_tier_a", lambda targets, reference: pd.DataFrame(
        {"suite": ["s"], "complaint_id": ["C1"], "entity_id": [""], "confidence": [""], "pass": [True]}))
    monkeypatch.setattr(eval_row, "tier_a_summary", lambda rows, targets: ("1/1", True))
    monkeypatch.setattr(eval_row, "BASELINE", str(tmp_path / "none.csv"))
    monkeypatch.setattr(sys, "argv", ["eval_row", "--check", "--reference", registry])
    assert eval_row.main() == 1  # Tier A meets target, the pin is off
    repin(registry, write=True)
    text, on = eval_row.pin_line(registry)
    assert on and text.startswith("generic pin: on (")
    assert eval_row.main() == 0


def test_a_failure_inside_repin_leaves_the_previous_pin_intact(tmp_path, monkeypatch):
    path = _old_pin(tmp_path, monkeypatch)
    before = path.read_text()
    registry = _registry(tmp_path / "reg.csv", _tax_rows(15))

    def boom(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(json, "dump", boom)
    with pytest.raises(RuntimeError):
        repin(registry, write=True)
    assert path.read_text() == before
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".pin-")] == []
