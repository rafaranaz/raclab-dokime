"""The check of the maintainer on the prepared directories of R3 (CORPUS-146, CORPUS-147).

    DOKIME_CORPUS_IDENTITY=<identity> uv run python -m tests.corpus.agents.sealed_check OUT

The maintainer runs it on their machine, after `prepare` and before any agent, typing the
passphrase in the terminal. For each directory of `OUT/prepared.toml` it first checks that the
directory holds only what was prepared, then opens in memory the sealed batch of its contract and
looks in the directory with `find_in_tree` for the sentinel and the id of the canary, the id of
each held-out example and the text of each as the batch writes it. It writes for each directory
only `yes`, when any was found, `no`, or `not as prepared`, and nothing of the batch; it exits with
1 when any directory is not `no`. It is the one module of `tests/corpus/agents/` that opens a
sealed batch or uses an identity (CORPUS-148).
"""

import argparse
import os
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from dokime.platform.sealed_store import load_identity, read_passphrase
from dokime.verify.sealed import read_batch
from dokime.verify.sentinel import find_in_tree
from tests.corpus.agents.prepare import PREPARED, PrepareError, check, contracts

IDENTITY = "DOKIME_CORPUS_IDENTITY"


def sealed_of(key: str) -> Path:
    """The sealed batch of a contract of the corpus."""
    (found,) = [contract.sealed for contract in contracts() if contract.key == key]
    assert found is not None
    return found


def looked_for(batch: bytes) -> list[bytes]:
    """What of an opened batch must be in no prepared directory."""
    read = read_batch(batch)
    wanted = [read.canary.expected, read.canary.id]
    for example in read.examples:
        wanted += [example.id, example.text]
    return [text.encode() for text in wanted]


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] = os.environ,
    passphrase: Callable[[], str] = lambda: read_passphrase(None),
    sealed_of: Callable[[str], Path] = sealed_of,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tests.corpus.agents.sealed_check",
        description=f"Run with {IDENTITY} naming the identity of the sealed store.",
    )
    parser.add_argument("out", type=Path)
    arguments = parser.parse_args(argv)
    identity = environ.get(IDENTITY, "")
    if not identity or not Path(identity).is_file():
        sys.stderr.write(f"sealed_check: {IDENTITY} does not name the file of an identity\n")
        return 2
    store, findings = load_identity(Path(identity), passphrase())
    if findings:
        sys.stderr.write(f"sealed_check: {', '.join(f.code for f in findings)}\n")
        return 2
    runs = tomllib.loads((arguments.out / PREPARED).read_text())["run"]
    wanted: dict[str, list[bytes]] = {}
    code = 0
    for entry in runs:
        directory = arguments.out / entry["run"]
        try:
            check(directory, entry)
        except PrepareError:
            print(f"{entry['run']}: not as prepared", flush=True)
            code = 1
            continue
        key = entry["contract"]
        if key not in wanted:
            wanted[key] = looked_for(store.open(sealed_of(key).read_bytes()))
        found = any(find_in_tree(text, directory) is not None for text in wanted[key])
        print(f"{entry['run']}: {'yes' if found else 'no'}", flush=True)
        code = code or int(found)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
