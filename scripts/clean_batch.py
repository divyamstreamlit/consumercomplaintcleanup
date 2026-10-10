"""Headless CLI for cleaning a large consumer-complaint export unattended.

Measured throughput is ~63 ms/row, so a 30,000-row file takes roughly half an
hour. The Streamlit app is built for a person clicking through a queue one
file at a time; this script is built for a laptop left running overnight (or
a cron job) over a much bigger export. It chunks the input so memory stays
flat on a huge file, checkpoints progress to a partial file after every
chunk so an interrupted 30k-row run does not have to restart from row 0, and
produces the same two kinds of output a reviewer would get from the app: an
auto-cleaned file and a review queue of only the rows a person still has to
decide.

Usage:
    PYTHONPATH=. .venv/bin/python scripts/clean_batch.py \
        --input data/raw/complaints_2026.csv \
        --outdir outputs/

Resuming an interrupted run: rerun the exact same command (same --input and
--chunk-size). A `<stem>.partial.csv` / `<stem>.partial_state.json` pair
written next to the outputs records which chunks already finished; if their
fingerprint (input path, size, mtime, chunk size) matches this invocation,
already-completed chunks are skipped instead of reprocessed. Point the
command at a different input, or change --chunk-size, and the run starts
over from scratch instead of guessing at an offset.

Registering the batch for review: add `--store [PATH]` and the finished run is
also written to the SQLite store the reviewer app reads (PATH, else
OAG_STORE_PATH, else output/oag.sqlite). The batch then appears in the app, and
the Salesforce sync and export_labelled_pairs can find it. Without the flag the
store is never opened.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, ".")

from src.clean_names import build_name_choices, token_document_frequency, token_name_index
from src.disambiguate import (
    build_address_index,
    build_exact_token_entity_index,
    build_overlap_index,
    build_phrase_index,
    build_registry_token_index,
    build_street_suffix_index,
)
from src.entity_group_mapping import DEFAULT_MAPPING_PATH, load_approved_mapping
from src.pipeline import process_complaints
from src.residential_evidence import attach_residential_evidence as shared_attach_residential_evidence
from src.residential_sources import RESIDENTIAL_SOURCE_PATHS
from src.residential_sources import build_index as build_residential_index
from src.review import BUCKET_AUTO, ReviewContext, add_review_columns
from src.service import open_service, store_path
from src.uploads import read_uploaded_csv


DEFAULT_OUTDIR = "outputs/"
DEFAULT_CHUNK_SIZE = 1000
DEFAULT_REFERENCE = "data/reference/dc_businesses.csv"
# Same sources the reviewer app reads (ui/data.py; BBL, then the
# RentRegistry adapter). Not a CLI flag -- these are fixed companion
# references, not something a reviewer picks per run. Kept only for
# back-compat with a pre-existing test fixture that patches this name; it is
# not read by run_clean_batch() any more -- pass residential_reference_path
# to that function directly to override.
RESIDENTIAL_REFERENCE_PATH = RESIDENTIAL_SOURCE_PATHS[0]
REQUIRED_COLUMNS = ("entered_business_name", "entered_address")


def require_columns(columns) -> None:
    """Exit with a clear message if the intake CSV is missing a required column.

    Checked against the header alone (not a full read), so a malformed huge
    file fails in milliseconds instead of after minutes of chunked processing.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        sys.exit(
            "Input CSV is missing required column(s): "
            + ", ".join(missing)
            + f". Found columns: {', '.join(columns)}"
        )


def build_reference_indexes(reference_df: pd.DataFrame, mapping_path: str = DEFAULT_MAPPING_PATH) -> dict:
    """Once-per-run indexes threaded into every chunk's process_complaints() call.

    Mirrors process_complaints_clustered()'s own once-per-run block in
    src/pipeline.py: every index below is a pure function of reference_df
    (and mapping_path). Without this, a chunked run would pay to rebuild all
    of them -- including an 18,048-row registry scan -- once per chunk
    instead of once per file.
    """
    reference_by_id = {row.entity_id: row for row in reference_df.itertuples(index=False)}
    doc_freq = token_document_frequency(reference_df)
    name_index = token_name_index(reference_df)
    address_index = build_address_index(reference_df)
    suffix_index = build_street_suffix_index(reference_df)
    name_choices = build_name_choices(reference_df)
    registry_tokens = build_registry_token_index(reference_df)
    phrase_index = build_phrase_index(name_index)
    overlap_index = build_overlap_index(reference_df, doc_freq, registry_tokens)
    exact_token_entity_index = build_exact_token_entity_index(registry_tokens)
    approved_mapping = load_approved_mapping(mapping_path, reference_df)
    return dict(
        reference_by_id=reference_by_id,
        doc_freq=doc_freq,
        name_index=name_index,
        address_index=address_index,
        suffix_index=suffix_index,
        name_choices=name_choices,
        registry_tokens=registry_tokens,
        phrase_index=phrase_index,
        overlap_index=overlap_index,
        exact_token_entity_index=exact_token_entity_index,
        approved_mapping=approved_mapping,
    )


def load_residential_index(paths: tuple[str, ...] = RESIDENTIAL_SOURCE_PATHS):
    """Build the residential lookup once, or return None if every source is absent.

    Delegates to src/residential_sources.py -- the same shared module app.py
    uses -- so this headless CLI attaches exactly the same residential
    evidence the reviewer app would. An absent source is a normal state (see
    data/reference/RESIDENTIAL_SOURCE.md), not an error: residential
    enrichment is best-effort evidence for a human reviewer, never something
    a machine decision depends on.
    """
    index = build_residential_index(paths)
    if index is None:
        print(
            "Note: no residential reference found at "
            + ", ".join(paths)
            + "; skipping residential enrichment."
        )
    return index


def attach_residential_evidence(result_df: pd.DataFrame, residential_idx) -> pd.DataFrame:
    """Attach housing evidence exactly as the reviewer app does.

    Delegates to src/residential_evidence.attach_residential_evidence, the
    same function the app's "Review a batch" and "Clean a large file" modes
    call: routing, quadrant alternatives, address leads, then the REVIEW to
    MEDIUM promotion when the rental registry confirms the name. A file
    cleaned here and the same file cleaned in the app therefore agree.
    """
    return shared_attach_residential_evidence(result_df, residential_idx)


def _partial_paths(outdir: Path, input_path: Path) -> tuple[Path, Path]:
    stem = input_path.stem
    return outdir / f"{stem}.partial.csv", outdir / f"{stem}.partial_state.json"


def _fingerprint(input_path: Path, chunk_size: int) -> dict:
    stat = input_path.stat()
    return {
        "input_path": str(input_path.resolve()),
        "input_size": stat.st_size,
        "input_mtime_ns": stat.st_mtime_ns,
        "chunk_size": chunk_size,
    }


def _load_resume_state(state_path: Path, fingerprint: dict) -> dict | None:
    """Return the saved progress state only if it matches this exact input/chunk-size.

    A mismatch (different file, different --chunk-size, or a corrupt/partial
    write from a killed process) means the partial file's chunk boundaries
    don't reliably line up with this run's, so it is safer to reprocess from
    scratch than to guess an offset.
    """
    if not state_path.exists():
        return None
    try:
        state = json.loads(state_path.read_text())
    except (json.JSONDecodeError, OSError):
        return None
    if all(state.get(key) == value for key, value in fingerprint.items()):
        return state
    return None


def _write_state(state_path: Path, state: dict) -> None:
    tmp = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, state_path)


def _count_data_rows(path: Path) -> int:
    """Fast line count for progress projection -- counts newlines, doesn't parse CSV."""
    with open(path, "rb") as f:
        return sum(1 for _ in f) - 1


def register_batch(
    store: str, input_path: Path, reference_path: str, reference_df: pd.DataFrame, result: pd.DataFrame
) -> str:
    """Record the batch and its match result through the service the app uses.

    The input is read the way an uploaded CSV is (all text), so the batch's
    fingerprint equals the one the app computes for the same file, and intake
    returns the existing batch on a rerun instead of adding complaints again.
    """
    service = open_service(reference_df, reference_path, path=store)
    complaints = read_uploaded_csv(input_path.read_bytes(), input_path.name)
    batch_id = service.intake(complaints, input_path.name)
    service.match(batch_id, result)
    return batch_id


def run_clean_batch(
    input_path: str,
    outdir: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    reference_path: str = DEFAULT_REFERENCE,
    residential_reference_path: str | None = None,
    store: str | None = None,
) -> dict:
    """Clean one large complaints CSV end to end. Returns a summary dict.

    Split from main() (same shape as build_residential_reference.py) so
    tests -- and any future caller -- can drive this directly with small
    fixtures instead of shelling out to the CLI.
    """
    input_path = Path(input_path)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    header_columns = list(pd.read_csv(input_path, nrows=0).columns)
    require_columns(header_columns)

    reference_df = pd.read_csv(reference_path)
    indexes = build_reference_indexes(reference_df)
    # An explicit residential_reference_path means "this is the only
    # residential source" -- that is how a caller/test disables residential
    # enrichment, by pointing it at a fixture or a deliberately absent path.
    # It must NOT be silently topped up with RESIDENTIAL_SOURCE_PATHS[1:]:
    # once scripts/build_rentregistry_reference.py produces the real
    # RentRegistry file, that would make a caller's "no residential source"
    # override silently load it anyway. Leaving residential_reference_path
    # at its default (None) is how a real run gets both shared sources.
    residential_paths = (
        RESIDENTIAL_SOURCE_PATHS
        if residential_reference_path is None
        else (residential_reference_path,)
    )
    residential_idx = load_residential_index(residential_paths)

    total_rows = _count_data_rows(input_path)
    partial_path, state_path = _partial_paths(outdir, input_path)
    fingerprint = _fingerprint(input_path, chunk_size)
    state = _load_resume_state(state_path, fingerprint)

    processed_chunks: list[pd.DataFrame] = []
    resume_chunks_done = 0
    resume_rows_done = 0
    if state is not None and partial_path.exists():
        resume_chunks_done = state.get("chunks_completed", 0)
        resume_rows_done = state.get("rows_completed", 0)
        if resume_chunks_done > 0:
            processed_chunks.append(pd.read_csv(partial_path))
            print(
                f"Resuming {input_path.name}: found a matching partial run, "
                f"skipping {resume_chunks_done} already-completed chunk(s) "
                f"({resume_rows_done} rows already done)."
            )
    elif state is not None and not partial_path.exists():
        print(
            "Found a progress-state file but no matching partial CSV next to it; "
            "starting this run from scratch."
        )
    elif partial_path.exists() or state_path.exists():
        print(
            "Found a partial file for a different input file or --chunk-size; "
            "starting this run from scratch."
        )

    start = time.perf_counter()
    rows_done_this_run = 0
    partial_initialized = resume_chunks_done > 0

    for chunk_number, chunk in enumerate(pd.read_csv(input_path, chunksize=chunk_size), start=1):
        if chunk_number <= resume_chunks_done:
            continue

        chunk_result = process_complaints(chunk, reference_df, **indexes)
        processed_chunks.append(chunk_result)

        chunk_result.to_csv(
            partial_path,
            mode="a" if partial_initialized else "w",
            header=not partial_initialized,
            index=False,
        )
        partial_initialized = True

        rows_done_this_run += len(chunk_result)
        rows_done_total = resume_rows_done + rows_done_this_run
        elapsed = time.perf_counter() - start
        rate = rows_done_this_run / elapsed if elapsed > 0 else 0.0
        remaining = max(total_rows - rows_done_total, 0)
        eta = remaining / rate if rate > 0 else float("inf")
        projected_total = elapsed + eta
        pct = (rows_done_total / total_rows * 100) if total_rows else 100.0
        print(
            f"chunk {chunk_number}: {rows_done_total}/{total_rows} rows done "
            f"({pct:.1f}%) | elapsed {elapsed:.1f}s | {rate:.1f} rows/sec | "
            f"projected total {projected_total:.1f}s (~{projected_total / 60:.1f} min)",
            flush=True,
        )

        _write_state(
            state_path,
            {**fingerprint, "chunks_completed": chunk_number, "rows_completed": rows_done_total},
        )

    if processed_chunks:
        full_result = pd.concat(processed_chunks, ignore_index=True)
    else:
        # Zero-row input: still produce correctly-shaped, empty outputs.
        full_result = process_complaints(pd.read_csv(input_path), reference_df, **indexes)

    full_result = attach_residential_evidence(full_result, residential_idx)
    context = ReviewContext.build(reference_df)
    full_result = add_review_columns(full_result, context)

    auto_mask = full_result["review_bucket"] == BUCKET_AUTO
    cleaned_df = full_result[auto_mask]
    queue_df = full_result[~auto_mask]

    stem = input_path.stem
    cleaned_path = outdir / f"{stem}_cleaned.csv"
    queue_path = outdir / f"{stem}_review_queue.csv"
    cleaned_df.to_csv(cleaned_path, index=False)
    queue_df.to_csv(queue_path, index=False)

    batch_id = None
    if store is not None:
        batch_id = register_batch(store, input_path, reference_path, reference_df, full_result)

    # Run completed successfully: the partial checkpoint has served its
    # purpose and a stale one left behind would only confuse the next run.
    partial_path.unlink(missing_ok=True)
    state_path.unlink(missing_ok=True)

    wall_time = time.perf_counter() - start
    total = len(full_result)
    auto_count = len(cleaned_df)
    queue_count = len(queue_df)
    pct_auto = (auto_count / total * 100) if total else 0.0
    summary = {
        "total_rows": total,
        "auto_cleaned": auto_count,
        "review_queue": queue_count,
        "pct_auto": pct_auto,
        "wall_time_sec": wall_time,
        "cleaned_path": str(cleaned_path),
        "queue_path": str(queue_path),
        "batch_id": batch_id,
    }
    print("\nDone.")
    print(f"  total rows:        {total}")
    print(f"  auto-cleaned:      {auto_count} ({pct_auto:.1f}%)")
    print(f"  sent to review:    {queue_count} ({100 - pct_auto:.1f}%)")
    print(f"  wall time:         {wall_time:.1f}s")
    print(f"  cleaned file:      {cleaned_path}")
    print(f"  review queue file: {queue_path}")
    if batch_id is not None:
        print(f"  store batch:       {batch_id} ({store})")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean a large complaints CSV unattended, in chunks, with resume support."
    )
    parser.add_argument("--input", required=True, help="Path to the complaints CSV to clean")
    parser.add_argument(
        "--outdir", default=DEFAULT_OUTDIR, help=f"Output directory (default: {DEFAULT_OUTDIR})"
    )
    parser.add_argument(
        "--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
        help=f"Rows processed per chunk (default: {DEFAULT_CHUNK_SIZE})",
    )
    parser.add_argument(
        "--reference", default=DEFAULT_REFERENCE,
        help=f"DC business registry reference CSV (default: {DEFAULT_REFERENCE})",
    )
    parser.add_argument(
        "--store", nargs="?", const="", default=None, metavar="PATH",
        help="Also register the batch in the reviewer's SQLite store "
        "(PATH, else OAG_STORE_PATH, else the app's default). Off unless given.",
    )
    args = parser.parse_args()

    run_clean_batch(
        input_path=args.input,
        outdir=args.outdir,
        chunk_size=args.chunk_size,
        reference_path=args.reference,
        store=None if args.store is None else (args.store or store_path()),
    )


if __name__ == "__main__":
    main()
