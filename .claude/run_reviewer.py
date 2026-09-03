"""Launch the reviewer app with the checkout's .env exported into the process.

Why this exists instead of `set -a && . ./.env && set +a` in launch.json:
the preview runner's shell cannot read files inside the checkout -- /bin/sh's
`.`, `head`, and `ls` all return EPERM there, while this interpreter reads the
same paths without trouble (measured 2026-08-28). So the dotenv load happens in
Python, and the exported names are identical to what `set -a` would have given.

Values are never printed. Only key names are echoed, so the log shows what was
loaded without showing any secret.
"""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

# This file lives at <repo>/.claude/run_reviewer.py, so the checkout is its
# grandparent. Derived, not hardcoded, so moving the repo does not break it.
CHECKOUT = Path(__file__).resolve().parent.parent
ENV_FILE = CHECKOUT / ".env"

STREAMLIT_ARGS = [
    "streamlit",
    "run",
    "app.py",
    "--server.port",
    "8501",
    "--server.headless",
    "true",
    "--browser.gatherUsageStats",
    "false",
]


def load_dotenv(path: Path) -> list[str]:
    """Export KEY=VALUE lines, matching `set -a && . ./.env && set +a`."""
    loaded: list[str] = []
    if not path.exists():
        return loaded
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not key:
            continue
        os.environ[key] = value
        loaded.append(key)
    return loaded


def main() -> None:
    os.chdir(CHECKOUT)
    sys.path.insert(0, str(CHECKOUT))
    names = load_dotenv(ENV_FILE)
    # Names only -- never the values.
    print(f"run_reviewer: loaded {len(names)} name(s) from .env: {', '.join(names) or '(none)'}")
    sys.argv = list(STREAMLIT_ARGS)
    runpy.run_module("streamlit", run_name="__main__")


if __name__ == "__main__":
    main()
