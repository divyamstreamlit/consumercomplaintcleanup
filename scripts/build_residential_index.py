"""Write data/reference/residential_index.pkl.gz, the prebuilt residential
index the app loads instead of building one at startup.

Re-run after rebuilding a residential source, adopting a MAR snapshot, or
changing the index code; until then the app ignores the stale file and
builds the index itself.

    PYTHONPATH=. .venv/bin/python scripts/build_residential_index.py
"""

import os
import time

from src.residential_sources import (
    PREBUILT_INDEX_PATH,
    RESIDENTIAL_SOURCE_PATHS,
    build_index,
    save_prebuilt_index,
)


def main() -> None:
    started = time.time()
    index = build_index(RESIDENTIAL_SOURCE_PATHS)
    if index is None:
        raise SystemExit("No residential source found; nothing to prebuild.")
    save_prebuilt_index(index, RESIDENTIAL_SOURCE_PATHS, PREBUILT_INDEX_PATH)
    size_mb = os.path.getsize(PREBUILT_INDEX_PATH) / 1e6
    print(f"Wrote {PREBUILT_INDEX_PATH} ({size_mb:.1f} MB, "
          f"{index.property_count} properties) in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
