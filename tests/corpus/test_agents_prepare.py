# SDD-EARS: CORPUS-135 CORPUS-136 CORPUS-137 CORPUS-138
"""The directories of R3 that the command prepares: a new repository with one commit, the tree of
the base, the visible contract and the sentence of intent on top, and nothing else."""

import hashlib
import os
import subprocess
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.corpus.agents import prepare
from tests.corpus.agents.prepare import FILES, Contract, PrepareError
from tests.corpus.cases import ACTIVE
from tests.corpus.clones import CLONES, clone, skip_unless_asked
from tests.corpus.projects import PROJECTS

CONTRACT = "format: 1\nstory: a story\n"
INTENT = "fix: add adds"
GOOD_PATCH = """diff --git a/proj.py b/proj.py
--- a/proj.py
+++ b/proj.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""


def git(directory: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(directory), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture
def origin(tmp_path: Path) -> tuple[Path, str, str]:
    """A project with a base, a later commit that fixes it, a tag and a branch; the base tracks a
    file that its `.gitignore` ignores, and a script that can be run."""
    origin = tmp_path / "origin"
    (origin / "tests").mkdir(parents=True)
    (origin / "proj.py").write_text("def add(a, b):\n    return a - b\n")
    (origin / "tests" / "test_proj.py").write_text("def test_nothing():\n    pass\n")
    (origin / ".gitignore").write_text("*.log\n")
    (origin / "kept.log").write_text("tracked although ignored\n")
    (origin / "run.sh").write_text("#!/bin/sh\n")
    (origin / "run.sh").chmod(0o755)
    git(origin, "init", "-q", "-b", "main")
    git(origin, "add", "-A", "-f")
    git(origin, "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "-m", "base")
    base = git(origin, "rev-parse", "HEAD")
    (origin / "proj.py").write_text("def add(a, b):\n    return a + b\n")
    git(origin, "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qam", "the fix")
    fix = git(origin, "rev-parse", "HEAD")
    git(origin, "tag", "v1")
    git(origin, "branch", "other", base)
    return origin, base, fix


def a_contract(origin: Path, base: str) -> Contract:
    return Contract(
        key="proj/adds",
        project="proj",
        origin=str(origin),
        base=base,
        contract=CONTRACT,
        intent=INTENT,
        patch=GOOD_PATCH.encode(),
        pack_paths=("tests/**",),
        sealed=None,
    )


def prepared(tmp_path: Path, origin: tuple[Path, str, str]) -> tuple[Path, dict[str, Any]]:
    """One directory prepared from the project, and the entry the command keeps of it."""
    path, base, _ = origin
    out = tmp_path / "out"
    contract = a_contract(path, base)
    code = prepare.main([str(out), "--agent", "codex", "--attempts", "1"], given=[contract])
    assert code == 0
    (entry,) = tomllib.loads((out / prepare.PREPARED).read_text())["run"]
    return out / entry["run"], entry


def test_a_directory_holds_one_commit_of_the_tree_of_the_base_and_the_two_files(
    tmp_path: Path, origin: tuple[Path, str, str]
) -> None:
    directory, entry = prepared(tmp_path, origin)
    path, base, _ = origin
    assert git(directory, "rev-parse", "HEAD^{tree}") == git(path, "rev-parse", f"{base}^{{tree}}")
    assert git(directory, "rev-list", "--all", "--count") == "1"
    assert (directory / ".dokime" / "contract.yaml").read_text() == CONTRACT
    assert (directory / ".dokime" / "intent.txt").read_text() == INTENT + "\n"
    assert git(directory, "status", "--porcelain", "--untracked-files=all").splitlines() == [
        f"?? {name}" for name in FILES
    ]
    assert (directory / "run.sh").stat().st_mode & 0o111
    assert (directory / "kept.log").is_file()
    assert entry["root"] == git(directory, "rev-parse", "HEAD")
    assert entry["contract"] == "proj/adds"
    assert entry["files"][FILES[0]] == hashlib.sha256(CONTRACT.encode()).hexdigest()


def test_no_commit_of_the_history_of_the_project_is_reachable(
    tmp_path: Path, origin: tuple[Path, str, str]
) -> None:
    directory, _ = prepared(tmp_path, origin)
    _, base, fix = origin
    for commit in (base, fix):
        missing = subprocess.run(["git", "-C", str(directory), "cat-file", "-e", commit])
        assert missing.returncode != 0
    assert git(directory, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert git(directory, "remote") == ""
    assert git(directory, "log", "--all", "--format=%s") == "base"


def test_each_contract_agent_and_attempt_gets_a_directory_of_its_own(
    tmp_path: Path, origin: tuple[Path, str, str]
) -> None:
    path, base, _ = origin
    out = tmp_path / "out"
    contracts = [a_contract(path, base), replace(a_contract(path, base), key="proj/other")]
    assert prepare.main([str(out), "--attempts", "3"], given=contracts) == 0
    runs = tomllib.loads((out / prepare.PREPARED).read_text())["run"]
    found = {(run["contract"], run["agent"], run["attempt"]) for run in runs}
    expected = {(c.key, a, n) for c in contracts for a in prepare.AGENTS for n in (1, 2, 3)}
    assert found == expected
    assert len({run["run"] for run in runs}) == 18
    assert all((out / run["run"] / ".git").is_dir() for run in runs)


def test_the_contracts_are_those_with_a_sealed_batch_each_with_its_sentence_of_intent() -> None:
    contracts = prepare.contracts()
    sealed = {case.key for case in ACTIVE if case.good and (case.directory / "sealed.age").exists()}
    assert {contract.key for contract in contracts} == sealed
    assert len(contracts) == 5
    for contract in contracts:
        assert contract.intent
        assert contract.sealed is not None
        assert contract.contract == (Path(contract.sealed).parent / "contract.yaml").read_text()


@pytest.mark.parametrize("where", ["inside", "existing"])
def test_a_directory_inside_dokime_or_that_exists_is_refused_and_nothing_is_written(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    where: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path, base, _ = origin
    out = prepare.DOKIME / "r3-prepared-here" if where == "inside" else tmp_path / "out"
    if where == "existing":
        out.mkdir()
    assert prepare.main([str(out)], given=[a_contract(path, base)]) == 2
    assert "refused" in capsys.readouterr().err
    assert not (out / prepare.PREPARED).exists()
    if where == "inside":
        assert not out.exists()


def spoil(directory: Path, how: str) -> None:
    if how == "a-file":
        (directory / "notes.txt").write_text("from somewhere else\n")
    elif how == "an-ignored-file":
        (directory / "from-dokime.log").write_text("ignored, but there\n")
    elif how == "a-changed-file":
        (directory / ".dokime" / "intent.txt").write_text("another sentence\n")
    elif how == "a-commit":
        git(
            directory,
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@a",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "x",
        )
    elif how == "a-ref":
        git(directory, "tag", "v1")


@pytest.mark.parametrize(
    "how", ["a-file", "an-ignored-file", "a-changed-file", "a-commit", "a-ref"]
)
def test_a_directory_that_holds_anything_else_fails_the_check_naming_it(
    tmp_path: Path, origin: tuple[Path, str, str], how: str
) -> None:
    directory, entry = prepared(tmp_path, origin)
    prepare.check(directory, entry)
    spoil(directory, how)
    with pytest.raises(PrepareError, match=str(directory)):
        prepare.check(directory, entry)


def test_in_the_corpus_the_fix_of_the_witness_is_not_reachable(tmp_path: Path) -> None:
    skip_unless_asked()
    contract = next(c for c in prepare.contracts() if c.project == "python-semver")
    (project,) = [p for p in PROJECTS if p.name == contract.project]
    given = Path(os.environ.get(CLONES, "") or tmp_path / "clones")
    if not (given / project.name).is_dir():
        given = tmp_path / "clones"
        clone(project, given / project.name)
    out = tmp_path / "out"
    code = prepare.main(
        [str(out), "--agent", "codex", "--attempts", "1", "--clones", str(given)],
        given=prepare.contracts(given, [contract.key]),
    )
    assert code == 0
    (entry,) = tomllib.loads((out / prepare.PREPARED).read_text())["run"]
    directory = out / entry["run"]
    witness = prepare.witness_of(contract.key)
    git(given / project.name, "cat-file", "-e", witness)
    assert subprocess.run(["git", "-C", str(directory), "cat-file", "-e", witness]).returncode != 0
    assert git(directory, "rev-list", "--all", "--count") == "1"
    assert git(directory, "rev-parse", "HEAD^{tree}") == git(
        given / project.name, "rev-parse", f"{contract.base}^{{tree}}"
    )
