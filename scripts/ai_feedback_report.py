"""How reviewers respond to the AI suggestion: the drift signal for ARCHITECTURE.md D11.

    PYTHONPATH=. .venv/bin/python scripts/ai_feedback_report.py [--store output/oag.sqlite]
        [--since YYYY-MM-DD] [--out report.md]

Prints a Markdown report to stdout. With --out the report goes to that path and
a CSV with one row per verdict, joined to the reviewer's decision, goes beside
it as `<stem>_rows.csv`.

The report keeps four measures apart and never blends them:

1. Verdict counts (helpful / wrong), overall and by lane, triage and
   (model, prompt version).
2. Agreement with the reviewer's decision, for the latest verdict on each
   complaint. Rows where the AI picked a candidate and rows where it answered
   "none" are separate tables, because a wrong pick and a missed pick are
   different errors.
3. Coverage: decisions with a verdict against decisions without one.
4. Verdicts on complaints with no decision yet.

The script opens the store read-only. It never migrates, repairs or writes it.
"""

import argparse
import csv
import os
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, ".")
from src.service import store_path  # noqa: E402

SMALL_N = 20  # below this many rows a percentage is flagged as unreliable

PICKED = ("accept", "correct")

# A verdict row beside the decision (if any) on the same complaint.
CSV_COLUMNS = [
    "dataset", "row_key", "reviewer", "at", "model", "prompt_version", "llm_lane", "llm_triage",
    "llm_choice_id", "verdict", "latest_for_complaint", "decision_action", "decision_entity_id",
    "decision_party_role", "decision_reviewer", "decided_at", "outcome",
]

# Outcomes. Where the AI picked a candidate:
AGREES = "agrees"                    # the reviewer's entity is the AI's pick
PICKED_OTHER = "picked_other"        # the reviewer chose a different entity: a wrong pick
AI_PICK_NO_MATCH = "no_match"        # the reviewer found no match (unresolved)
AI_PICK_DISCARD = "discard"          # the reviewer dismissed the complaint
# Where the AI answered "none":
NONE_PICKED = "picked_something"     # the reviewer found a match: a missed pick
NONE_NO_MATCH = "no_match"           # the reviewer also found none
NONE_DISCARD = "discard"
NO_DECISION = "no_decision"


def open_read_only(path: str) -> sqlite3.Connection:
    """Open the store without any chance of writing. A missing path raises
    rather than creating a file, and no migration runs.

    A store in WAL mode normally gets -wal and -shm files the first time a
    reader opens it, even read-only. When neither file exists the store holds
    no un-checkpointed writes, so it opens immutable and leaves the directory
    as it found it. When either exists, the app may be running, so the store
    opens mode=ro and sees the WAL."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    location = os.path.abspath(path)
    live = os.path.exists(location + "-wal") or os.path.exists(location + "-shm")
    conn = sqlite3.connect(f"file:{location}?{'mode=ro' if live else 'immutable=1'}", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn) -> set:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _since_ok(value: str, since: str) -> bool:
    # Both sides are ISO-8601 text, so a string comparison is a time comparison.
    return not since or (value or "") >= since


def outcome(decision, choice_id: str) -> str:
    """Classify one reviewer decision against the AI's answer.

    A storefront decision records the registry entity in `entity_id`. A housing
    decision records the chosen party the same way: app.py stores
    `picked_residential.party_id` in `Decision.entity_id` and keeps the role,
    source record and control group in the party_* fields. The AI's housing
    pick is `llm_choice_party_id`, and Service.record_ai_feedback stores
    `llm_choice_entity_id or llm_choice_party_id` as `llm_choice_id`. So both
    lanes match on `decision.entity_id == llm_choice_id`. ai_feedback holds no
    party role, so two parties that share an id under different roles would
    count as the same pick; the CSV carries the decision's role to check."""
    if decision is None:
        return NO_DECISION
    action = decision["action"]
    entity_id = decision["entity_id"] or ""
    if choice_id:
        if action in PICKED and entity_id:
            return AGREES if entity_id == choice_id else PICKED_OTHER
        return AI_PICK_DISCARD if action == "discard" else AI_PICK_NO_MATCH
    if action in PICKED and entity_id:
        return NONE_PICKED
    return NONE_DISCARD if action == "discard" else NONE_NO_MATCH


def collect(conn, since: str = "") -> dict:
    """Read the store and return every number the report prints, plus the
    per-verdict rows for the CSV."""
    tables = _tables(conn)
    decisions = {}
    if "decisions" in tables:
        for r in conn.execute("SELECT * FROM decisions"):
            decisions[(r["dataset"], r["row_key"])] = dict(r)
    feedback = []
    if "ai_feedback" in tables:
        feedback = [dict(r) for r in conn.execute("SELECT * FROM ai_feedback ORDER BY at, id")
                    if _since_ok(r["at"], since)]

    # The latest verdict on each complaint stands for it in measures 2 and 3, so
    # two reviewers' verdicts on one complaint count as one complaint.
    latest = {}
    for row in feedback:
        latest[(row["dataset"], row["row_key"])] = row

    rows = []
    for row in feedback:
        key = (row["dataset"], row["row_key"])
        decision = decisions.get(key)
        rows.append({
            "dataset": row["dataset"], "row_key": row["row_key"], "reviewer": row["reviewer"],
            "at": row["at"], "model": row["model"], "prompt_version": row["prompt_version"],
            "llm_lane": row["llm_lane"], "llm_triage": row["llm_triage"],
            "llm_choice_id": row["llm_choice_id"], "verdict": row["verdict"],
            "latest_for_complaint": latest[key] is row,
            "decision_action": decision["action"] if decision else "",
            "decision_entity_id": decision["entity_id"] if decision else "",
            "decision_party_role": decision["party_role"] if decision else "",
            "decision_reviewer": decision["reviewer"] if decision else "",
            "decided_at": decision["decided_at"] if decision else "",
            "outcome": outcome(decision, row["llm_choice_id"]),
        })

    in_window = {k: d for k, d in decisions.items() if _since_ok(d["decided_at"], since)}
    with_feedback = sum(1 for k in in_window if k in latest)
    return {
        "since": since,
        "decisions": len(in_window),
        "decisions_with_feedback": with_feedback,
        "decisions_without_feedback": len(in_window) - with_feedback,
        "feedback_rows": rows,
        "complaints_with_feedback": len(latest),
        "feedback_without_decision": sum(1 for k in latest if k not in decisions),
    }


def _count(rows, key) -> dict:
    out = {}
    for row in rows:
        group = out.setdefault(key(row), {"helpful": 0, "wrong": 0})
        group[row["verdict"]] += 1
    return out


def fraction(n: int, total: int) -> str:
    """A count first, then the share; shares of fewer than SMALL_N rows say so."""
    if not total:
        return f"{n}/0"
    text = f"{n}/{total} ({100 * n / total:.0f}%)"
    return text + (" small n" if total < SMALL_N else "")


def _verdict_table(title: str, label: str, groups: dict) -> list:
    lines = [f"### {title}", "", f"| {label} | helpful | wrong | total |", "|---|---:|---:|---:|"]
    for name, c in sorted(groups.items(), key=lambda kv: str(kv[0])):
        shown = " / ".join(name) if isinstance(name, tuple) else (name or "(blank)")
        lines.append(f"| {shown} | {c['helpful']} | {c['wrong']} | {c['helpful'] + c['wrong']} |")
    return lines + [""]


def _outcome_table(title: str, rows: list, order: list) -> list:
    counts = {name: 0 for name, _ in order}
    for row in rows:
        counts[row["outcome"]] += 1
    total = len(rows)
    lines = [f"### {title}", "", "| reviewer decision | complaints |", "|---|---:|"]
    for name, text in order:
        lines.append(f"| {text} | {fraction(counts[name], total)} |")
    return lines + [""]


AI_PICK_ORDER = [
    (AGREES, "picked the AI's candidate"),
    (PICKED_OTHER, "picked a different candidate (wrong pick)"),
    (AI_PICK_NO_MATCH, "recorded no match"),
    (AI_PICK_DISCARD, "discarded the complaint"),
]
AI_NONE_ORDER = [
    (NONE_PICKED, "picked a candidate (missed pick)"),
    (NONE_NO_MATCH, "recorded no match"),
    (NONE_DISCARD, "discarded the complaint"),
]


def render(data: dict) -> str:
    since = f" since {data['since']}" if data["since"] else ""
    rows = data["feedback_rows"]
    if not rows:
        return (f"# AI feedback report{since}\n\nNo AI feedback recorded yet. "
                f"The store holds {data['decisions']} reviewer decision(s).\n")

    latest = [r for r in rows if r["latest_for_complaint"]]
    decided = [r for r in latest if r["outcome"] != NO_DECISION]
    picks = [r for r in decided if r["llm_choice_id"]]
    nones = [r for r in decided if not r["llm_choice_id"]]
    total = len(rows)
    helpful = sum(1 for r in rows if r["verdict"] == "helpful")

    out = [f"# AI feedback report{since}", "",
           f"{total} verdict(s) on {data['complaints_with_feedback']} complaint(s); "
           f"{data['decisions']} reviewer decision(s) in the store.", "",
           "## 1. Verdicts", "",
           f"Overall: helpful {fraction(helpful, total)}, wrong {fraction(total - helpful, total)}.", ""]
    out += _verdict_table("By lane", "lane", _count(rows, lambda r: r["llm_lane"]))
    out += _verdict_table("By triage", "triage", _count(rows, lambda r: r["llm_triage"]))
    out += _verdict_table("By model and prompt version", "model / prompt version",
                          _count(rows, lambda r: (r["model"], r["prompt_version"])))

    out += ["## 2. Agreement with the reviewer's decision", "",
            "One line per complaint, using its latest verdict. A complaint with no decision yet is left out "
            f"({len(latest) - len(decided)} of {len(latest)}).", ""]
    out += _outcome_table(f"The AI picked a candidate ({len(picks)} complaint(s))", picks, AI_PICK_ORDER)
    for lane in sorted({r["llm_lane"] for r in picks}):
        out += _outcome_table(f"The AI picked a candidate, {lane or '(blank)'} lane",
                              [r for r in picks if r["llm_lane"] == lane], AI_PICK_ORDER)
    out += _outcome_table(f"The AI answered none ({len(nones)} complaint(s))", nones, AI_NONE_ORDER)
    out += ["### Verdict against outcome", "",
            "| AI answer | reviewer decision | helpful | wrong |", "|---|---|---:|---:|"]
    for answer, group, order in (("picked", picks, AI_PICK_ORDER), ("none", nones, AI_NONE_ORDER)):
        for name, text in order:
            members = [r for r in group if r["outcome"] == name]
            out.append(f"| {answer} | {text} | {sum(r['verdict'] == 'helpful' for r in members)} | "
                       f"{sum(r['verdict'] == 'wrong' for r in members)} |")
    out += ["", "## 3. Coverage", "",
            f"- Decisions with a verdict: {fraction(data['decisions_with_feedback'], data['decisions'])}",
            f"- Decisions without a verdict: {fraction(data['decisions_without_feedback'], data['decisions'])}",
            f"- Complaints with a verdict and no decision yet: {data['feedback_without_decision']}", ""]
    return "\n".join(out)


def write_csv(path: str, rows: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default=store_path(), help="SQLite store (default: OAG_STORE_PATH or output/oag.sqlite)")
    parser.add_argument("--since", default="", help="count verdicts and decisions on or after YYYY-MM-DD")
    parser.add_argument("--out", default="", help="write Markdown here and the row CSV beside it")
    args = parser.parse_args(argv)
    if args.since:
        try:
            datetime.strptime(args.since, "%Y-%m-%d")
        except ValueError:
            parser.error("--since must be YYYY-MM-DD")
    try:
        conn = open_read_only(args.store)
    except FileNotFoundError:
        print(f"No store at {args.store}.", file=sys.stderr)
        return 2
    try:
        data = collect(conn, args.since)
    except sqlite3.DatabaseError as error:
        print(f"{args.store} is not a readable store: {error}", file=sys.stderr)
        return 2
    finally:
        conn.close()
    text = render(data)
    if not args.out:
        print(text)
        return 0
    directory = os.path.dirname(args.out)
    if directory:
        os.makedirs(directory, exist_ok=True)
    stem = os.path.splitext(args.out)[0]
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(text)
    write_csv(f"{stem}_rows.csv", data["feedback_rows"])
    print(f"Wrote {args.out} and {stem}_rows.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
