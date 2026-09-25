"""Export reviewer decisions as labelled pairs, split into train and held-out.

    PYTHONPATH=. .venv/bin/python scripts/export_labelled_pairs.py --out-dir OUT [--store output/oag.sqlite]

Writes OUT/pairs_train.csv and OUT/pairs_held_out.csv (src/labels.py). The
held-out file is for final evaluation only; never tune on it.
"""

import argparse
import os
import sys

sys.path.insert(0, ".")
from src.labels import labelled_pairs  # noqa: E402
from src.service import store_path  # noqa: E402
from src.store import Store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default=store_path())
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    pairs = labelled_pairs(Store(args.store))
    os.makedirs(args.out_dir, exist_ok=True)
    for split in ("train", "held_out"):
        part = pairs[pairs["split"] == split]
        part.to_csv(os.path.join(args.out_dir, f"pairs_{split}.csv"), index=False)
        print(f"{split:9s} {part['row_key'].nunique():5d} complaints {len(part):6d} pairs "
              f"{int(part['label'].sum()):5d} positive")
    return 0


if __name__ == "__main__":
    sys.exit(main())
