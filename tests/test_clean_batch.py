"""Tests for the headless large-file CLI (scripts/clean_batch.py).

Uses small (tens-of-rows) fixtures only -- never data/synthetic/*.csv --
per the project's eval-data boundary.
"""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from src.pipeline import process_complaints
from src.review import BUCKET_AUTO

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "clean_batch.py"
_SPEC = importlib.util.spec_from_file_location("clean_batch", _SCRIPT)
clean_batch = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(clean_batch)


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {
                "entity_id": "E006",
                "registered_name": "Starbucks Coffee",
                "address_line1": "1801 Connecticut Ave NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20009,
            },
            {
                "entity_id": "Dfa025039034e",
                "registered_name": "Dupont Circle Pharmacy",
                "address_line1": "1506 21st St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20036,
            },
            {
                "entity_id": "E009",
                "registered_name": "Whole Foods Market",
                "address_line1": "1440 P St NW",
                "city": "Washington",
                "state": "DC",
                "zip": 20005,
            },
        ]
    )


def _write_reference(tmp_path, reference_df) -> Path:
    path = tmp_path / "reference.csv"
    reference_df.to_csv(path, index=False)
    return path


def _complaint_rows(n_auto: int, n_unresolved: int) -> list[dict]:
    """A mix of exact-match rows (-> BUCKET_AUTO) and garbage rows (-> not auto)."""
    auto_pool = [
        ("Starbucks Coffee", "1801 Connecticut Ave NW"),
        ("Whole Foods Market", "1440 P St NW"),
        ("Dupont Circle Pharmacy", "1506 21st St NW"),
    ]
    rows = []
    for i in range(n_auto):
        name, address = auto_pool[i % len(auto_pool)]
        rows.append(
            {
                "complaint_id": f"AUTO-{i}",
                "entered_business_name": name,
                "entered_address": address,
            }
        )
    for i in range(n_unresolved):
        rows.append(
            {
                "complaint_id": f"UNK-{i}",
                "entered_business_name": f"Zzz Totally Unknown Garbage {i}",
                "entered_address": "999 Nowhere Ave NW",
            }
        )
    return rows


def _write_complaints(tmp_path, rows, name="complaints.csv") -> Path:
    path = tmp_path / name
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


# ---------------------------------------------------------------------------
# Column validation
# ---------------------------------------------------------------------------


def test_require_columns_exits_naming_missing_columns():
    with pytest.raises(SystemExit) as exc_info:
        clean_batch.require_columns(["complaint_id", "entered_business_name"])
    message = str(exc_info.value)
    missing_clause = message.split("Found columns")[0]
    assert "entered_address" in missing_clause
    # entered_business_name was present, so it must not be named as missing.
    assert "entered_business_name" not in missing_clause


def test_run_clean_batch_exits_on_missing_column(tmp_path, reference_df):
    reference_path = _write_reference(tmp_path, reference_df)
    bad_path = tmp_path / "bad.csv"
    pd.DataFrame([{"complaint_id": "1", "entered_business_name": "X"}]).to_csv(bad_path, index=False)

    with pytest.raises(SystemExit) as exc_info:
        clean_batch.run_clean_batch(
            input_path=str(bad_path),
            outdir=str(tmp_path / "out"),
            chunk_size=10,
            reference_path=str(reference_path),
        )
    assert "entered_address" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Auto / review-queue split
# ---------------------------------------------------------------------------


def test_auto_review_split(tmp_path, reference_df, monkeypatch):
    # No residential source at this path -> residential enrichment is
    # skipped, same as app.py behaves with an absent reference.
    monkeypatch.setattr(clean_batch, "RESIDENTIAL_REFERENCE_PATH", str(tmp_path / "no_such_residential.csv.gz"))

    reference_path = _write_reference(tmp_path, reference_df)
    rows = _complaint_rows(n_auto=4, n_unresolved=3)
    input_path = _write_complaints(tmp_path, rows)
    outdir = tmp_path / "out"

    summary = clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(outdir),
        chunk_size=10,
        reference_path=str(reference_path),
        residential_reference_path=str(tmp_path / "no_such_residential.csv.gz"),
    )

    assert summary["total_rows"] == 7
    assert summary["auto_cleaned"] == 4
    assert summary["review_queue"] == 3

    cleaned = pd.read_csv(summary["cleaned_path"])
    queue = pd.read_csv(summary["queue_path"])
    assert len(cleaned) == 4
    assert len(queue) == 3
    assert set(cleaned["review_bucket"]) == {BUCKET_AUTO}
    assert BUCKET_AUTO not in set(queue["review_bucket"])
    # Every auto row actually resolved to a real registry entity.
    assert cleaned["entity_id"].notna().all()


def test_explicit_residential_override_is_the_only_source(tmp_path, reference_df, monkeypatch):
    """An explicit residential_reference_path must not be silently topped up
    with RESIDENTIAL_SOURCE_PATHS[1:].

    Regression test: once scripts/build_rentregistry_reference.py produces
    the real RentRegistry file at RESIDENTIAL_SOURCE_PATHS[1], a caller that
    points residential_reference_path at an absent fixture path (as
    test_auto_review_split and friends do, to disable residential
    enrichment) must still see *only* that path -- not that path plus the
    now-real RentRegistry file appended behind it.
    """
    seen = {}

    def _fake_load_residential_index(paths):
        seen["paths"] = paths
        return None

    monkeypatch.setattr(clean_batch, "load_residential_index", _fake_load_residential_index)

    reference_path = _write_reference(tmp_path, reference_df)
    input_path = _write_complaints(tmp_path, _complaint_rows(n_auto=1, n_unresolved=0))
    override_path = str(tmp_path / "no_such_residential.csv.gz")

    clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(tmp_path / "out"),
        chunk_size=10,
        reference_path=str(reference_path),
        residential_reference_path=override_path,
    )

    assert seen["paths"] == (override_path,)


def test_default_residential_paths_are_the_full_shared_source_list(tmp_path, reference_df, monkeypatch):
    """Leaving residential_reference_path at its default (None) -- what the
    real CLI's main() does, since it never passes this kwarg -- must load
    the full shared RESIDENTIAL_SOURCE_PATHS list, not just the first entry.
    """
    seen = {}

    def _fake_load_residential_index(paths):
        seen["paths"] = paths
        return None

    monkeypatch.setattr(clean_batch, "load_residential_index", _fake_load_residential_index)

    reference_path = _write_reference(tmp_path, reference_df)
    input_path = _write_complaints(tmp_path, _complaint_rows(n_auto=1, n_unresolved=0))

    clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(tmp_path / "out"),
        chunk_size=10,
        reference_path=str(reference_path),
    )

    assert seen["paths"] == clean_batch.RESIDENTIAL_SOURCE_PATHS


def test_cli_attaches_housing_evidence_exactly_as_the_app_does(tmp_path, reference_df, monkeypatch):
    """The CLI and the app's bulk mode share src/residential_evidence, so a
    file cleaned in either one gets the same housing columns and the same
    REVIEW-to-MEDIUM promotion. This test used to be unnecessary because the
    CLI had a narrower copy that wrote three columns and promoted nothing;
    the two disagreed on any row the promotion reaches."""
    from src import residential_evidence

    calls = []
    real = residential_evidence.attach_residential_evidence

    def _spy(result_df, index):
        calls.append(len(result_df))
        return real(result_df, index)

    monkeypatch.setattr(clean_batch, "shared_attach_residential_evidence", _spy)
    reference_path = _write_reference(tmp_path, reference_df)
    input_path = _write_complaints(tmp_path, _complaint_rows(n_auto=2, n_unresolved=2))
    clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(tmp_path / "out"),
        chunk_size=10,
        reference_path=str(reference_path),
        residential_reference_path=str(tmp_path / "no_such_residential.csv.gz"),
    )
    assert calls, "the CLI did not call the shared housing function"
    written = pd.concat(pd.read_csv(p) for p in (tmp_path / "out").glob("*.csv"))
    for column in ("residential_routed", "residential_candidates", "residential_quadrant_alternatives",
                   "residential_address_leads", "residential_reclassified"):
        assert column in written.columns


# ---------------------------------------------------------------------------
# Chunking parity with a single pass
# ---------------------------------------------------------------------------


def test_chunking_produces_same_row_count_as_single_pass(tmp_path, reference_df):
    reference_path = _write_reference(tmp_path, reference_df)
    rows = _complaint_rows(n_auto=9, n_unresolved=6)
    input_path = _write_complaints(tmp_path, rows)

    # Single-pass baseline using the pipeline function directly.
    baseline = process_complaints(pd.DataFrame(rows), reference_df)
    assert len(baseline) == 15

    outdir = tmp_path / "out_chunked"
    summary = clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(outdir),
        chunk_size=4,  # forces multiple uneven chunks over 15 rows
        reference_path=str(reference_path),
        residential_reference_path=str(tmp_path / "no_such_residential.csv.gz"),
    )

    assert summary["total_rows"] == len(baseline) == 15
    assert summary["auto_cleaned"] + summary["review_queue"] == 15

    cleaned = pd.read_csv(summary["cleaned_path"])
    queue = pd.read_csv(summary["queue_path"])
    assert len(cleaned) + len(queue) == 15
    # No duplicated or dropped complaint_ids across the chunk boundaries.
    all_ids = pd.concat([cleaned["complaint_id"], queue["complaint_id"]])
    assert sorted(all_ids) == sorted(row["complaint_id"] for row in rows)


# ---------------------------------------------------------------------------
# Resumability
# ---------------------------------------------------------------------------


def test_resume_skips_already_completed_chunks(tmp_path, reference_df, capsys):
    reference_path = _write_reference(tmp_path, reference_df)
    reference_df_loaded = pd.read_csv(reference_path)
    rows = _complaint_rows(n_auto=4, n_unresolved=2)  # 6 rows, chunk_size=2 -> 3 chunks
    input_path = _write_complaints(tmp_path, rows)
    outdir = tmp_path / "out"
    outdir.mkdir()
    chunk_size = 2

    # Fabricate the on-disk state of a run that finished chunk 1 (rows 0-1)
    # and was then interrupted, using the script's own helpers/pipeline call
    # so the partial file has the exact shape run_clean_batch expects.
    indexes = clean_batch.build_reference_indexes(reference_df_loaded)
    first_chunk = pd.DataFrame(rows[:chunk_size])
    first_chunk_result = process_complaints(first_chunk, reference_df_loaded, **indexes)

    partial_path, state_path = clean_batch._partial_paths(outdir, input_path)
    first_chunk_result.to_csv(partial_path, index=False)
    fingerprint = clean_batch._fingerprint(input_path, chunk_size)
    state_path.write_text(json.dumps({**fingerprint, "chunks_completed": 1, "rows_completed": chunk_size}))

    summary = clean_batch.run_clean_batch(
        input_path=str(input_path),
        outdir=str(outdir),
        chunk_size=chunk_size,
        reference_path=str(reference_path),
        residential_reference_path=str(tmp_path / "no_such_residential.csv.gz"),
    )

    captured = capsys.readouterr()
    assert "resuming" in captured.out.lower()
    assert "skipping 1" in captured.out.lower()

    # If the resume logic double-processed or dropped the resumed chunk,
    # this total would be wrong (12 if chunk 1 got reprocessed and appended
    # twice, 4 if it were silently dropped). 6 proves neither happened.
    assert summary["total_rows"] == 6
    assert summary["auto_cleaned"] + summary["review_queue"] == 6

    # A completed run cleans up its own checkpoint.
    assert not partial_path.exists()
    assert not state_path.exists()


# ---------------------------------------------------------------------------
# --store: register the batch in the reviewer's SQLite store
# ---------------------------------------------------------------------------


def _run(tmp_path, reference_df, outdir, **kwargs):
    reference_path = _write_reference(tmp_path, reference_df)
    complaints = _write_complaints(tmp_path, _complaint_rows(3, 2))
    return clean_batch.run_clean_batch(
        input_path=str(complaints),
        outdir=str(tmp_path / outdir),
        chunk_size=10,
        reference_path=str(reference_path),
        residential_reference_path=str(tmp_path / "absent.csv"),
        **kwargs,
    )


def test_store_off_writes_no_store_and_same_outputs(tmp_path, reference_df, monkeypatch):
    """Without --store the store is never opened and outputs match a store run."""
    db = tmp_path / "never.sqlite"
    monkeypatch.setenv("OAG_STORE_PATH", str(db))
    plain = _run(tmp_path, reference_df, "plain")
    assert not db.exists()
    assert plain["batch_id"] is None
    stored = _run(tmp_path, reference_df, "stored", store=str(tmp_path / "s.sqlite"))
    for key in ("cleaned_path", "queue_path"):
        # run_id is a fresh random id per run, so it is the one column that differs.
        a = pd.read_csv(plain[key], dtype=str).drop(columns=["run_id"])
        b = pd.read_csv(stored[key], dtype=str).drop(columns=["run_id"])
        pd.testing.assert_frame_equal(a, b)


def test_store_registers_batch_and_result(tmp_path, reference_df):
    from src.store import Store

    db = tmp_path / "s.sqlite"
    summary = _run(tmp_path, reference_df, "out", store=str(db))
    store = Store(str(db))
    assert store.get_batch(summary["batch_id"]) is not None
    assert store.complaint_count(summary["batch_id"]) == 5
    assert store.get_result(summary["batch_id"]) is not None


def test_store_rerun_does_not_duplicate_complaints(tmp_path, reference_df):
    from src.store import Store

    db = tmp_path / "s.sqlite"
    first = _run(tmp_path, reference_df, "out1", store=str(db))
    second = _run(tmp_path, reference_df, "out2", store=str(db))
    assert first["batch_id"] == second["batch_id"]
    store = Store(str(db))
    assert store.complaint_count(first["batch_id"]) == 5
    assert store.conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == 1
