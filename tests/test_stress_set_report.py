"""Bind `scripts/build_stress_set_report.py`'s replicated pre-nets to the pipeline's.

WHY THIS FILE EXISTS. The report script re-implements the two safety nets
`src/pipeline.py` applies before its address rescue, and says so in its own
comment: "Replicate pipeline.py's two pre-nets, because both can knock a
HIGH/MEDIUM name band down to REVIEW and thereby *open* the address rescue."
That replication hardcodes both the membership and the order. MEASURED
2026-09-07: the order currently matches, and nothing guarded it -- there was no
test of any kind for that script.

This is a drift risk, not a live bug, and nothing here should be read as
reporting a defect.

What makes it worth guarding is *what* drifts. `docs/tasks/STRESS_SET_ROW_REPORT.csv`
is a diagnostic instrument -- its `route_to_confidence` and `pre_net_veto`
columns are how a human reasons about why a row landed where it did. A third
pre-net added to `src/pipeline.py`, or the two reordered, leaves the worksheet
silently reporting the old mechanism. A tool that misreports *why* is this
project's signature failure; `docs/DIAGNOSIS_FAILURE_CATALOGUE.md` is 32 entries
long because of it.

HOW THE COMPARISON IS MADE. Both files are parsed with `ast` and the pre-nets
are read out structurally: a pre-net is a call to a name imported from
`src.disambiguate` that appears in an `if` test, before that function's first
call to `disambiguate_by_address`. Line numbers are used only to order and to
locate the rescue within a single parse -- none is written down here, so
ordinary edits above these lines cannot break the test, and the brittleness the
brief warned about (`docs/tasks/TASK_DOCDRIFT1_constant_and_veto_drift_guards.md`
§4, option 1) does not apply in this form.

WHAT THIS DOES NOT CATCH, stated so nobody reads more assurance into it than it
carries. It compares membership and order, not semantics. `src/pipeline.py`
applies its two nets as sequential `if` statements whose second is guarded by
`entity_id is not None`, so a fired first net skips the second; the report
script writes the same thing as `if`/`elif`. Those agree today. A change to the
*guard* on the pipeline's second net -- rather than to which nets there are or
what order they run in -- would diverge without failing here. The brief's option
2 (extracting the pair into one shared helper both callers use) is what would
close that gap, and it changes `src/`, so it stays a question for the owner
rather than a build.
"""

import ast

import pytest

PIPELINE_PATH = "src/pipeline.py"
REPORT_PATH = "scripts/build_stress_set_report.py"

# The function in each file that runs a complaint through name matching, the
# pre-nets, and then the address rescue.
PIPELINE_FUNC = "process_complaints"
REPORT_FUNC = "main"

# The rescue both pre-nets exist to open. Its first call marks the end of the
# pre-net window in either file.
RESCUE = "disambiguate_by_address"

# MEASURED 2026-09-07 against src/pipeline.py:225 and :240. Written down so a
# reordering that happens to be mirrored in *both* files still surfaces as a
# deliberate change here rather than passing silently.
EXPECTED_PRE_NETS = [
    "conflicts_with_entered_address",
    "lacks_distinctive_name_evidence",
]


def _parse(path: str) -> ast.Module:
    return ast.parse(open(path, encoding="utf-8").read(), filename=path)


def _names_imported_from_disambiguate(tree: ast.Module) -> set[str]:
    return {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "src.disambiguate"
        for alias in node.names
    }


def _function(tree: ast.Module, name: str, path: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(
        f"{path} has no function named {name!r}. If it was renamed, update this "
        "test rather than deleting it -- the replication it guards is still there."
    )


def pre_nets(path: str, func_name: str) -> list[str]:
    """The veto predicates `func_name` applies before its first address rescue.

    Structural, not textual: a pre-net is a call to a `src.disambiguate` name
    that sits inside an `if` test earlier in the function than the first
    `disambiguate_by_address` call. Index builders and post-rescue checks are
    excluded by construction -- a builder is an assignment, not a test, and a
    post-rescue veto is past the cutoff.
    """
    tree = _parse(path)
    imported = _names_imported_from_disambiguate(tree)
    assert imported, f"{path} imports nothing from src.disambiguate"

    func = _function(tree, func_name, path)

    rescue_lines = [
        node.lineno
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == RESCUE
    ]
    assert rescue_lines, (
        f"{path}::{func_name} never calls {RESCUE}. The pre-net window is "
        "defined as everything before that call, so this test cannot mean "
        "anything until the call is found."
    )
    rescue_line = min(rescue_lines)

    found = [
        (node.lineno, node.func.id)
        for branch in ast.walk(func)
        if isinstance(branch, ast.If)
        for node in ast.walk(branch.test)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in imported
    ]
    return [name for line, name in sorted(found) if line < rescue_line]


@pytest.fixture(scope="module")
def pipeline_pre_nets():
    return pre_nets(PIPELINE_PATH, PIPELINE_FUNC)


def test_pipeline_pre_nets_are_the_two_this_test_was_written_against(pipeline_pre_nets):
    """The pipeline still applies exactly the two pre-nets, in the known order.

    Asserted separately from the replication check so that adding a third net to
    `src/pipeline.py` reports itself here -- as a change needing a decision --
    instead of only showing up as a mismatch against a script that was never the
    authority.
    """
    assert pipeline_pre_nets == EXPECTED_PRE_NETS, (
        f"{PIPELINE_PATH}::{PIPELINE_FUNC} now applies {pipeline_pre_nets} before "
        f"{RESCUE}, not {EXPECTED_PRE_NETS}.\n\n"
        f"If that is intended, mirror it in {REPORT_PATH} and update "
        "EXPECTED_PRE_NETS in the same commit, then regenerate "
        "docs/tasks/STRESS_SET_ROW_REPORT.csv -- its pre_net_veto column reports "
        "this mechanism and goes stale silently otherwise."
    )


def test_report_script_replicates_the_pipeline_pre_nets_in_order(pipeline_pre_nets):
    """The worksheet's replicated nets match the pipeline's, membership and order.

    Order matters and is not incidental: the first net to fire is the one the
    worksheet names in `pre_net_veto`, so two nets swapped would attribute a
    row's REVIEW to the wrong cause while every count in the report stayed the
    same.
    """
    replicated = pre_nets(REPORT_PATH, REPORT_FUNC)
    assert replicated == pipeline_pre_nets, (
        f"{REPORT_PATH}::{REPORT_FUNC} replicates {replicated}, but "
        f"{PIPELINE_PATH}::{PIPELINE_FUNC} applies {pipeline_pre_nets}.\n\n"
        "The worksheet would report the old mechanism for every row. Bring the "
        "replication back in line, then regenerate "
        "docs/tasks/STRESS_SET_ROW_REPORT.csv from a clean tree."
    )
