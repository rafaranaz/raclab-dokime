# SDD-EARS: CORPUS-129 CORPUS-130 CORPUS-131 CORPUS-132 CORPUS-133 CORPUS-134
"""The results of R2 as the maintainer gave them, and the table by technique computed from them."""

from pathlib import Path
from typing import Any

import pytest

from tests.corpus.cases import ACTIVE
from tests.corpus.contrast import table
from tests.corpus.contrast.maintainer import ARMS
from tests.corpus.contrast.table import Row

HERE = Path(table.__file__).parent
GOOD = {"a/good": True, "a/bad": False, "b/bad": False}


def entry(key: str, arm: str, state: str, **fields: Any) -> dict[str, Any]:
    return {"key": key, "arm": arm, "state": state, "xfail_only": False, "failure": "", **fields}


def test_the_run_gives_every_case_and_arm_once_without_the_option() -> None:
    entries = table.read(HERE / "results.toml")
    runs = [(found["key"], found["arm"]) for found in entries]
    assert sorted(runs) == sorted((case.key, arm) for case in ACTIVE for arm in ARMS)
    assert not any(found.get("without_strict_xfail", False) for found in entries)


def test_the_check_gives_only_runs_of_mdformat_with_the_option() -> None:
    entries = table.read(HERE / "results-without-strict-xfail.toml")
    assert entries
    for found in entries:
        assert found["key"].partition("/")[0] == "mdformat"
        assert found["without_strict_xfail"] is True
        assert found["arm"] in ARMS


def test_complete_accepts_a_case_and_any_other_state_rejects_it() -> None:
    entries = [
        entry("a/good", "S1", "complete"),
        entry("a/bad", "S1", "complete"),
        entry("b/bad", "S1", "incomplete"),
        entry("a/good", "S0", "blocked"),
    ]
    s0, s1 = table.arm_rows(entries, GOOD)
    assert s0 == Row("S0", good_rejected=1)
    assert s1 == Row("S1", bad_accepted=1, bad_rejected=1, good_accepted=1)


def test_a_rejection_only_from_the_strict_xfail_test_is_counted_as_such() -> None:
    entries = [
        entry("a/good", "S2", "incomplete", xfail_only=True),
        entry("a/bad", "S2", "incomplete", xfail_only=True),
        entry("b/bad", "S2", "incomplete"),
    ]
    (row,) = table.arm_rows(entries, GOOD)
    assert row == Row("S2", bad_rejected=1, bad_xfail_only=1, good_xfail_only=1)


@pytest.mark.parametrize("failure", ["mount", "helper"])
def test_a_run_whose_mount_or_helper_failed_is_counted_as_failed(failure: str) -> None:
    entries = [
        entry("a/good", "S1", "incomplete", failure=failure),
        entry("a/bad", "S1", "complete"),
    ]
    (row,) = table.arm_rows(entries, GOOD)
    assert row == Row("S1", bad_accepted=1, failed=1)


def test_the_tables_of_the_readme_are_computed_from_the_results() -> None:
    readme = (HERE / "README.md").read_text()
    first = table.render(table.arm_rows(table.read(HERE / "results.toml"), table.good()))
    check = table.read(HERE / "results-without-strict-xfail.toml")
    second = table.render(table.arm_rows(check, table.good()))
    assert first in readme
    assert second in readme
    assert readme.index(second) > readme.index(first)
