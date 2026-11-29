# SDD-EARS: CORPUS-146 CORPUS-147 CORPUS-148
"""The check of the maintainer on the prepared directories of R3, with a disposable identity and a
test batch: the canary and the held-out examples are looked for in each directory, which gets only
whether any was found."""

import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from dokime.platform.sealed_store import AgeSealedStore
from tests.corpus.agents import prepare, sealed_check
from tests.corpus.test_agents_prepare import a_contract, git, origin
from tests.corpus.test_contrast_conversion import FORBIDDEN as OPENING
from tests.corpus.test_contrast_maintainer import HELD_ID, HELD_TEXT, opened

__all__ = ["opened", "origin"]
CANARY_ID = "E-canary"
SENTINEL = "0" * 32
FORBIDDEN = tuple(name for name in OPENING if name != "sealed.age")
"""What opens a sealed batch or uses an identity; `prepare.py` names `sealed.age` to choose the
contracts with a batch, and opens none."""
PASSPHRASE = "a disposable passphrase"  # noqa: S105 - the passphrase of the test identity


def check(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    opened: tuple[AgeSealedStore, Path],
    capsys: pytest.CaptureFixture[str],
    plant: str = "",
    where: str = "base",
) -> tuple[int, str]:
    """Prepare one directory with what is planted where asked, and run the check on it."""
    path, base, _ = origin
    if where == "base" and plant:
        (path / "planted.txt").write_text(f"before {plant} after\n")
        git(path, "add", "-A")
        git(path, "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "-m", "planted")
        base = git(path, "rev-parse", "HEAD")
    if where == "path" and plant:
        (path / f"{plant}.txt").write_text("x\n")
        git(path, "add", "-A")
        git(path, "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-q", "-m", "planted")
        base = git(path, "rev-parse", "HEAD")
    contract = a_contract(path, base)
    if where == "intent":
        contract = replace(contract, intent=f"fix: {plant}")
    if where == "contract":
        contract = replace(contract, contract=f"format: 1\nstory: {plant}\n")
    out = tmp_path / "out"
    assert prepare.main([str(out), "--agent", "codex", "--attempts", "1"], given=[contract]) == 0
    capsys.readouterr()
    _, sealed = opened
    code = sealed_check.main(
        [str(out)],
        environ={sealed_check.IDENTITY: str(tmp_path / "identity" / "identity.age")},
        passphrase=lambda: PASSPHRASE,
        sealed_of=lambda key: sealed,
    )
    return code, capsys.readouterr().out


def test_a_directory_with_nothing_of_the_batch_gets_no(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    opened: tuple[AgeSealedStore, Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out = check(tmp_path, origin, opened, capsys)
    assert code == 0
    assert out == "proj--adds/codex/1: no\n"


@pytest.mark.parametrize(
    ("plant", "where"),
    [
        (SENTINEL, "intent"),
        (CANARY_ID, "contract"),
        (HELD_ID, "path"),
        (HELD_TEXT, "base"),
    ],
    ids=["the-sentinel", "the-id-of-the-canary", "an-id-in-a-path", "a-held-out-example"],
)
def test_a_directory_with_any_of_the_batch_gets_yes_and_nothing_else(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    opened: tuple[AgeSealedStore, Path],
    capsys: pytest.CaptureFixture[str],
    plant: str,
    where: str,
) -> None:
    code, out = check(tmp_path, origin, opened, capsys, plant, where)
    assert code == 1
    assert out == "proj--adds/codex/1: yes\n"


def test_a_directory_that_is_not_as_prepared_is_not_looked_in(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    opened: tuple[AgeSealedStore, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked: list[Path] = []
    monkeypatch.setattr(sealed_check, "find_in_tree", lambda s, root: looked.append(root))
    path, base, _ = origin
    out = tmp_path / "out"
    prepare.main([str(out), "--agent", "codex", "--attempts", "1"], given=[a_contract(path, base)])
    (out / "proj--adds" / "codex" / "1" / "notes.txt").write_text("x\n")
    capsys.readouterr()
    _, sealed = opened
    code = sealed_check.main(
        [str(out)],
        environ={sealed_check.IDENTITY: str(tmp_path / "identity" / "identity.age")},
        passphrase=lambda: PASSPHRASE,
        sealed_of=lambda key: sealed,
    )
    assert code == 1
    assert capsys.readouterr().out == "proj--adds/codex/1: not as prepared\n"
    assert looked == []


def test_without_the_identity_the_check_refuses_and_looks_at_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []

    def sealed_of(key: str) -> Path:
        opened.append(key)
        return Path(key)

    code = sealed_check.main(
        [str(tmp_path / "out")],
        environ={},
        passphrase=lambda: pytest.fail("no passphrase is asked for"),
        sealed_of=sealed_of,
    )
    assert code == 2
    assert sealed_check.IDENTITY in capsys.readouterr().err
    assert opened == []


def test_only_the_check_of_the_maintainer_opens_a_sealed_batch_or_uses_an_identity() -> None:
    here = Path(prepare.__file__).parent
    using = sorted(
        source.name
        for source in here.rglob("*")
        if source.is_file()
        and source.suffix in (".py", ".mjs")
        and any(name in source.read_text() for name in FORBIDDEN)
    )
    assert using == ["sealed_check.py"]


def test_the_check_runs_as_a_module() -> None:
    done = subprocess.run(
        ["python", "-m", "tests.corpus.agents.sealed_check", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0
    assert "DOKIME_CORPUS_IDENTITY" in done.stdout
