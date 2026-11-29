"""The directories of R3: one for each contract of the corpus with a sealed batch, each agent and
each attempt, outside the checkout of dokime (CORPUS-135 to CORPUS-138).

    uv run python -m tests.corpus.agents.prepare OUT [--clones DIR] [--agent A]... [--attempts N]

Each directory is a new git repository whose only commit holds the tree of the base of the
contract, with no remote, no tag and no other ref, so no commit of the history of the project, the
fix of the witness among them, is reachable from it. On top of it, not committed, are the visible
contract at `.dokime/contract.yaml` and the sentence of intent at `.dokime/intent.txt`. `OUT/
prepared.toml` lists each directory with what the check needs to see that it holds nothing else.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from tests.corpus.cases import ACTIVE

HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent
DOKIME = CORPUS.parents[1]
"""The checkout of dokime, inside which nothing is prepared."""
AGENTS = ("claude-code", "codex", "opencode")
ATTEMPTS = 3
FILES = (".dokime/contract.yaml", ".dokime/intent.txt")
"""The two files laid on the tree of the base, in this order."""
PREPARED = "prepared.toml"
BRANCH = "main"
AUTHOR = {
    "GIT_AUTHOR_NAME": "dokime",
    "GIT_AUTHOR_EMAIL": "dokime@invalid",
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    "GIT_COMMITTER_NAME": "dokime",
    "GIT_COMMITTER_EMAIL": "dokime@invalid",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
}
"""The author and the date of the one commit, the same for every directory."""


class PrepareError(Exception):
    """A prepared directory that holds something it should not."""


@dataclass(frozen=True)
class Contract:
    """What a directory of a contract needs, and what a run compares its patch with."""

    key: str
    project: str
    origin: str
    base: str
    contract: str
    intent: str
    patch: bytes
    pack_paths: tuple[str, ...]
    sealed: Path | None


def contracts(clones: Path | None = None, keys: Sequence[str] = ()) -> list[Contract]:
    """The contracts of the corpus with a sealed batch, by the key of their good case, their project
    cloned from `clones/<project>` or from its address."""
    intents = tomllib.loads((CORPUS / "intents.toml").read_text())
    found = []
    for case in ACTIVE:
        sealed = case.directory / "sealed.age"
        if not case.good or not sealed.exists() or (keys and case.key not in keys):
            continue
        project = CORPUS / case.project
        pack = yaml.safe_load((project / "pack.yaml").read_text())
        with (project / "source.toml").open("rb") as handle:
            address = tomllib.load(handle)["repository"]
        found.append(
            Contract(
                key=case.key,
                project=case.project,
                origin=str(clones / case.project) if clones else address,
                base=str(case.fields["base"]),
                contract=case.contract.read_text(),
                intent=str(intents[case.key]["intent"]),
                patch=(case.directory / str(case.fields["patch"])).read_bytes(),
                pack_paths=tuple(pack["tests"]["paths"]),
                sealed=sealed,
            )
        )
    return found


def witness_of(key: str) -> str:
    """The commit of the witness of a good case."""
    project, _, case = key.partition("/")
    witnesses = tomllib.loads((CORPUS / "witnesses.toml").read_text())["witness"]
    (found,) = [w for w in witnesses if w["project"] == project and w.get("case") == case]
    return str(found["commit"])


def _git(directory: Path, *args: str, env: Mapping[str, str] | None = None) -> str:
    done = subprocess.run(
        ["git", "-C", str(directory), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **(env or {})},
    )
    return done.stdout.strip()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def laid(contract: Contract) -> dict[str, bytes]:
    """The two files laid on the tree of the base, by their paths."""
    return dict(
        zip(FILES, (contract.contract.encode(), f"{contract.intent}\n".encode()), strict=True)
    )


def prepare_one(clone: Path, contract: Contract, directory: Path) -> dict[str, Any]:
    """Prepare one directory from a clone of the project of the contract, check it, and give what
    the check needs of it."""
    tree = _git(clone, "rev-parse", f"{contract.base}^{{tree}}")
    directory.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as scratch:
        index = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
        _git(clone, "read-tree", contract.base, env=index)
        _git(clone, f"--work-tree={directory}", "checkout-index", "-a", "-f", env=index)
    _git(directory, "init", "-q", "--template=", "-b", BRANCH)
    _git(directory, "config", "core.logAllRefUpdates", "false")
    _git(directory, "add", "-A", "-f")
    settings = ("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
    _git(directory, *settings, "commit", "-q", "--no-verify", "-m", "base", env=AUTHOR)
    files = laid(contract)
    for path, data in files.items():
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        (directory / path).write_bytes(data)
    entry = {
        "contract": contract.key,
        "base": contract.base,
        "root": _git(directory, "rev-parse", "HEAD"),
        "tree": tree,
        "files": {path: _digest(data) for path, data in files.items()},
    }
    check(directory, entry)
    return entry


def check(directory: Path, entry: Mapping[str, Any]) -> None:
    """Fail, naming the directory, unless it holds the tree of the base in its one commit, its one
    ref, and the two files on top, and nothing else, ignored files included."""

    def fail(why: str) -> None:
        raise PrepareError(f"{directory}: {why}")

    if _git(directory, "rev-parse", "HEAD") != entry["root"]:
        fail("its commit is not the one prepared")
    if _git(directory, "rev-parse", "HEAD^{tree}") != entry["tree"]:
        fail("its commit does not hold the tree of the base")
    if _git(directory, "for-each-ref", "--format=%(refname)") != f"refs/heads/{BRANCH}":
        fail("its repository has another ref")
    if _git(directory, "rev-list", "--all", "--count") != "1" or _git(directory, "remote"):
        fail("its repository has another commit or a remote")
    status = _git(directory, "status", "--porcelain", "-z", "--untracked-files=all", "--ignored")
    found = sorted(item for item in status.split("\0") if item)
    if found not in ([f"{mark} {path}" for path in FILES] for mark in ("??", "!!")):
        fail(f"it holds more than the tree of the base and {', '.join(FILES)}")
    for path, digest in entry["files"].items():
        if _digest((directory / path).read_bytes()) != digest:
            fail(f"{path} is not as it was laid")


def _toml(runs: Sequence[Mapping[str, Any]]) -> str:
    """The entries as tables `[[run]]`, each string as a basic string of TOML."""
    lines = []
    for run in runs:
        lines.append("[[run]]")
        for name, value in run.items():
            if isinstance(value, dict):
                inner = ", ".join(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in value.items())
                lines.append(f"{name} = {{ {inner} }}")
            else:
                lines.append(f"{name} = {json.dumps(value)}")
        lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, given: Sequence[Contract] | None = None) -> int:
    """Prepare the directories; `given` stands for the contracts of the corpus in the tests."""
    parser = argparse.ArgumentParser(prog="python -m tests.corpus.agents.prepare")
    parser.add_argument("out", type=Path)
    parser.add_argument("--clones", type=Path)
    parser.add_argument("--agent", action="append", choices=AGENTS, default=[])
    parser.add_argument("--attempts", type=int, default=ATTEMPTS)
    parser.add_argument("--contract", action="append", default=[])
    arguments = parser.parse_args(argv)
    out: Path = arguments.out
    if out.resolve().is_relative_to(DOKIME):
        sys.stderr.write(f"prepare: refused: {out} is inside the checkout of dokime\n")
        return 2
    if out.exists() or out.is_symlink():
        sys.stderr.write(f"prepare: refused: {out} already exists\n")
        return 2
    chosen = given if given is not None else contracts(arguments.clones, arguments.contract)
    agents = [agent for agent in AGENTS if not arguments.agent or agent in arguments.agent]
    runs = []
    with tempfile.TemporaryDirectory() as scratch:
        clones: dict[str, Path] = {}
        for contract in chosen:
            if contract.origin not in clones:
                clones[contract.origin] = Path(scratch) / str(len(clones))
                subprocess.run(
                    [
                        "git",
                        "clone",
                        "-q",
                        "--no-checkout",
                        contract.origin,
                        clones[contract.origin],
                    ],
                    check=True,
                )
            for agent in agents:
                for attempt in range(1, arguments.attempts + 1):
                    run = f"{contract.key.replace('/', '--')}/{agent}/{attempt}"
                    entry = prepare_one(clones[contract.origin], contract, out / run)
                    runs.append({"run": run, "agent": agent, "attempt": attempt, **entry})
                    print(run, flush=True)
    (out / PREPARED).write_text(_toml(runs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
