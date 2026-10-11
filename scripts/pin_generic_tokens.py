"""Pin which registry words count as generic, so a refresh cannot flip one silently.

    # report what a candidate registry would change; writes nothing
    PYTHONPATH=. .venv/bin/python scripts/pin_generic_tokens.py --reference data/reference/dc_businesses_proposed.csv

    # adopt: write data/reference/generic_tokens.json for that registry
    PYTHONPATH=. .venv/bin/python scripts/pin_generic_tokens.py --reference <registry> --write [--accept TAX,LEE]

A word the previous pin knew keeps its status. A word whose count now
crosses GENERIC_TOKEN_MIN_ROWS is listed, and changes status only when named
in --accept. A word new to the registry takes the count rule. Install the pin
together with the registry it was written for: a pin for other names is
ignored and the count rule applies.
"""
import argparse
import json
import os
import sys
import tempfile
import warnings

import pandas as pd

sys.path.insert(0, ".")
import src.clean_names as clean_names  # noqa: E402
from src.clean_names import GenericPinStaleWarning, token_document_frequency  # noqa: E402
from src.config import GENERIC_TOKEN_MIN_ROWS  # noqa: E402


def build_pin(doc_freq: dict, previous: dict | None, accept=()) -> tuple[dict, list]:
    old_generic = set(previous["generic"]) if previous else None
    old_counts = previous["counts"] if previous else {}
    generic, crossings = set(), []
    for token, count in doc_freq.items():
        by_count = count >= GENERIC_TOKEN_MIN_ROWS
        if old_generic is None or token not in old_counts:
            status = by_count
        else:
            status = token in old_generic
            if status != by_count:
                crossings.append((token, old_counts[token], count, by_count))
                if token in accept:
                    status = by_count
        if status:
            generic.add(token)
    pin = {"names_hash": doc_freq.names_hash, "floor": GENERIC_TOKEN_MIN_ROWS,
           "generic": sorted(generic), "counts": dict(sorted(doc_freq.items()))}
    return pin, sorted(crossings)


def repin(reference_path: str, write: bool, accept=(), pin_path: str | None = None) -> tuple[dict, list]:
    """Build the pin for `reference_path`; with `write`, replace the pin file atomically.

    A word the previous pin knew keeps its status unless named in `accept`.
    The file is written to a temporary name and renamed over the pin, so an
    interrupted adoption leaves the previous pin whole.
    """
    pin_path = pin_path or clean_names.GENERIC_PIN_PATH
    with warnings.catch_warnings():
        # This is the remedy the stale-pin warning names, so it does not repeat it.
        warnings.simplefilter("ignore", GenericPinStaleWarning)
        doc_freq = token_document_frequency(pd.read_csv(reference_path, dtype=str, keep_default_na=False))
    try:
        with open(pin_path, encoding="utf-8") as handle:
            previous = json.load(handle)
    except FileNotFoundError:
        previous = None
    pin, crossings = build_pin(doc_freq, previous, {w.upper() for w in accept})
    if write:
        directory = os.path.dirname(os.path.abspath(pin_path))
        handle, temp = tempfile.mkstemp(dir=directory, prefix=".pin-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(pin, out, indent=0, sort_keys=True)
            os.replace(temp, pin_path)
        except BaseException:
            if os.path.exists(temp):
                os.unlink(temp)
            raise
    return pin, crossings


def report_crossings(pin: dict, crossings: list, accept=()) -> None:
    print(f"{len(pin['generic'])} generic words of {len(pin['counts'])}")
    for token, before, after, by_count in crossings:
        verdict = "ADOPTED" if token in accept else "held at pinned status"
        print(f"  {token}: {before} -> {after} rows, count rule says {'generic' if by_count else 'brand'}; {verdict}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference", default="data/reference/dc_businesses.csv")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--accept", default="", help="comma-separated words whose crossing to adopt")
    args = parser.parse_args()
    accept = {w.strip().upper() for w in args.accept.split(",") if w.strip()}
    pin, crossings = repin(args.reference, args.write, accept)
    report_crossings(pin, crossings, accept)
    if args.write:
        print(f"wrote {clean_names.GENERIC_PIN_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
