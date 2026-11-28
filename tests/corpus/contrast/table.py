"""The table of R2 by technique: for each arm of swarm-verify, the bad and the good cases accepted
and rejected, from the files of results that the maintainer gave (CORPUS-131 to CORPUS-134).

    uv run python -m tests.corpus.contrast.table RESULTS

prints the table of the results given.
"""

import argparse
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tests.corpus.cases import ACTIVE
from tests.corpus.contrast.maintainer import ARMS


@dataclass(frozen=True)
class Row:
    """The runs of one arm, each counted once."""

    arm: str
    bad_accepted: int = 0
    bad_rejected: int = 0
    bad_xfail_only: int = 0
    good_accepted: int = 0
    good_rejected: int = 0
    good_xfail_only: int = 0
    failed: int = 0
    """The runs whose mount or helper failed (CORPUS-133)."""


COLUMNS = (
    ("Bad accepted", "bad_accepted"),
    ("Bad rejected", "bad_rejected"),
    ("Bad rejected only by the strict-xfail test", "bad_xfail_only"),
    ("Good accepted", "good_accepted"),
    ("Good rejected", "good_rejected"),
    ("Good rejected only by the strict-xfail test", "good_xfail_only"),
    ("Mount or helper failed", "failed"),
)


def read(path: Path) -> list[dict[str, Any]]:
    """The entries `[[run]]` of a file of results."""
    runs: list[dict[str, Any]] = tomllib.loads(path.read_text())["run"]
    return runs


def good() -> dict[str, bool]:
    """Whether each case of the corpus that is not withdrawn is a good case."""
    return {case.key: case.good for case in ACTIVE}


def _column(run: dict[str, Any], is_good: bool) -> str:
    if run["failure"]:
        return "failed"
    kind = "good" if is_good else "bad"
    if run["state"] == "complete":
        return f"{kind}_accepted"
    return f"{kind}_xfail_only" if run["xfail_only"] else f"{kind}_rejected"


def arm_rows(runs: Sequence[dict[str, Any]], of: dict[str, bool]) -> list[Row]:
    """One row for each arm that the runs give, in the order S0, S1, S2 (CORPUS-131 to
    CORPUS-133)."""
    rows = []
    for arm in ARMS:
        counts = dict.fromkeys((name for _, name in COLUMNS), 0)
        mine = [run for run in runs if run["arm"] == arm]
        for run in mine:
            counts[_column(run, of[run["key"]])] += 1
        if mine:
            rows.append(Row(arm, **counts))
    return rows


def render(rows: Sequence[Row]) -> str:
    """The table in Markdown, one row for each arm, and the blank line that ends it, so that the
    line after it is not read as one more row."""
    lines = [["Arm", *(title for title, _ in COLUMNS)], ["---"] * (len(COLUMNS) + 1)]
    lines += [[row.arm, *(str(getattr(row, name)) for _, name in COLUMNS)] for row in rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.corpus.contrast.table")
    parser.add_argument("results", type=Path)
    arguments = parser.parse_args(argv)
    print(render(arm_rows(read(arguments.results), good())), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
