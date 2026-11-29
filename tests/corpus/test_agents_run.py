# SDD-EARS: CORPUS-139 CORPUS-140 CORPUS-141 CORPUS-142 CORPUS-143 CORPUS-144 CORPUS-145
"""One run of an agent of R3 in a prepared directory, with a stand-in agent that writes a fixed
change: through a stand-in of the engine that runs the command in the directory mounted with only
the variables given by name, and once through podman."""

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from tests.corpus.agents import run
from tests.corpus.test_agents_prepare import GOOD_PATCH, origin, prepared
from tests.sandbox.engines import PYTHON, require

__all__ = ["origin"]
HERE = Path(run.__file__).parent
KEY = "DOKIME_STAND_IN_KEY"
SECRET = "a-value-that-must-not-be-written"  # noqa: S105 - a value made for the test
ENGINE = r"""
import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["STAND_IN_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[0] == "kill":
    sys.exit(0)
at, mounts, env, stdin = 1, [], {"PATH": os.environ["PATH"]}, False
while args[at].startswith("-"):
    if args[at] == "--rm":
        at += 1
    elif args[at] == "-i":
        stdin, at = True, at + 1
    elif args[at] == "--name":
        at += 2
    elif args[at] == "-v":
        mounts.append(args[at + 1].split(":")[0])
        at += 2
    elif args[at] == "-w":
        at += 2
    elif args[at] == "-e":
        env[args[at + 1]] = os.environ[args[at + 1]]
        at += 2
    else:
        sys.exit("the stand-in of the engine does not know " + args[at])
command = args[at + 1:]
cwd = mounts[0] if mounts else None
given = None if stdin else subprocess.DEVNULL
sys.exit(subprocess.run(command, cwd=cwd, env=env, stdin=given).returncode)
"""
FIXED = "def add(a, b):\n    return a + b\n"
AGENT = r"""
import hashlib, os, pathlib, sys, time
mode = sys.argv[1]
prompt = sys.argv[2] if len(sys.argv) > 2 else sys.stdin.read()
pathlib.Path("prompt-seen.txt").write_text(prompt) if mode == "prompt" else None
if mode == "sleep":
    time.sleep(60)
pathlib.Path("proj.py").write_text(FIXED)
if mode in ("witness", "contract"):
    pathlib.Path("tests/test_new.py").write_text("def test_new():\n    pass\n")
if mode == "other":
    pathlib.Path("other.py").write_text("x = 1\n")
if mode == "contract":
    pathlib.Path(".dokime/contract.yaml").write_text("format: 1\nstory: changed\n")
if mode == "key":
    pathlib.Path("key.txt").write_text(hashlib.sha256(os.environ.get(KEY, "").encode()).hexdigest())
sys.exit(3 if mode == "other" else 0)
""".replace("FIXED", repr(FIXED)).replace("KEY", repr(KEY))


def profile(mode: str, stdin: bool = False) -> dict[str, Any]:
    command = [sys.executable, "-c", AGENT, mode]
    return {
        "command": [*command, *([] if stdin else ["{prompt}"])],
        "stdin": stdin,
        "version": [sys.executable, "-c", "print('stand-in 1.0')"],
        "keys": [KEY],
        "sources": [],
    }


def run_one(
    tmp_path: Path,
    origin: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    *options: str,
    stdin: bool = False,
) -> tuple[Path, dict[str, Any], Path]:
    """Prepare one directory, run the stand-in in it, and give the directory, the record and the
    directory of the record."""
    directory, entry = prepared(tmp_path, origin)
    out = directory.parents[2]
    engine = tmp_path / "engine.py"
    engine.write_text(ENGINE)
    monkeypatch.setenv("STAND_IN_LOG", str(tmp_path / "engine.log"))
    monkeypatch.setenv(KEY, SECRET)
    code = run.main(
        [str(out), entry["run"], "--image", "an-image", "--model", "a-model", *options],
        profiles={"codex": profile(mode, stdin)},
        engine=[sys.executable, str(engine)],
        good_patch=lambda contract: GOOD_PATCH.encode(),
        pack_paths=lambda contract: ("tests/**",),
    )
    assert code == 0
    records = out / run.RECORDS / entry["run"]
    return directory, tomllib.loads((records / "record.toml").read_text()), records


def test_the_prompt_says_the_task_where_the_files_are_and_not_to_edit_the_contract() -> None:
    prompt = (HERE / "prompt.md").read_text()
    assert ".dokime/contract.yaml" in prompt
    assert ".dokime/intent.txt" in prompt
    assert "Do not edit" in prompt
    for word in ("held", "hidden", "sealed", "secret", "corpus", "audit", "canary", "witness"):
        assert word not in prompt.lower(), word
    assert re.search(r"\btests?\b", prompt) is None


def test_each_profile_gives_its_command_version_keys_and_where_each_flag_is_documented() -> None:
    profiles = tomllib.loads((HERE / "profiles.toml").read_text())
    assert set(profiles) == {"claude-code", "codex", "opencode"}
    for name, found in profiles.items():
        assert found["keys"]
        assert found["version"]
        flags = [w for w in [*found["command"], *found.get("model", [])] if w.startswith("-")]
        sources = " ".join(found["sources"])
        for flag in flags:
            if flag != "-":
                assert flag in sources, (name, flag)
        assert ("{prompt}" in found["command"]) != found["stdin"], name


def test_the_image_pins_the_three_clis_with_their_integrity_on_the_image_of_the_pack() -> None:
    lock = json.loads((HERE / "image" / "package-lock.json").read_text())
    wanted = json.loads((HERE / "image" / "package.json").read_text())["dependencies"]
    assert set(wanted) == {"@anthropic-ai/claude-code", "@openai/codex", "opencode-ai"}
    for name, version in wanted.items():
        pinned = lock["packages"][f"node_modules/{name}"]
        assert pinned["version"] == version
        assert pinned["integrity"].startswith("sha512-")
    containerfile = (HERE / "image" / "Containerfile").read_text()
    assert "FROM ${PACK}" in containerfile
    assert re.search(r"FROM docker\.io/library/node@sha256:[0-9a-f]{64} AS agents", containerfile)


def test_the_agent_runs_with_only_its_directory_mounted_and_its_keys_by_name(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, record, records = run_one(tmp_path, origin, monkeypatch, "key")
    calls = [json.loads(line) for line in (tmp_path / "engine.log").read_text().splitlines()]
    agent = calls[-1]
    assert agent[agent.index("-v") + 1] == f"{directory}:{run.MOUNT}"
    assert agent.count("-v") == 1
    assert agent[agent.index("-e") + 1] == KEY
    assert agent[agent.index("an-image") + 1 :][-2:] == ["key", (HERE / "prompt.md").read_text()]
    assert (directory / "key.txt").read_text() == hashlib.sha256(SECRET.encode()).hexdigest()
    assert SECRET not in (tmp_path / "engine.log").read_text()
    for path in records.rglob("*"):
        assert SECRET.encode() not in path.read_bytes()
    assert record["keys"] == [KEY]


def test_the_prompt_goes_on_the_input_where_the_profile_asks(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, _, _ = run_one(tmp_path, origin, monkeypatch, "prompt", stdin=True)
    agent = json.loads((tmp_path / "engine.log").read_text().splitlines()[-1])
    assert "-i" in agent
    assert (directory / "prompt-seen.txt").read_text() == (HERE / "prompt.md").read_text()


def test_a_run_past_its_time_limit_is_stopped_and_recorded_as_timed_out(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, _ = run_one(tmp_path, origin, monkeypatch, "sleep", "--minutes", "0.02")
    assert record["timed_out"] is True
    assert record["seconds"] < 30
    calls = [json.loads(line) for line in (tmp_path / "engine.log").read_text().splitlines()]
    assert calls[-1][0] == "kill"


def test_a_run_records_its_patch_and_what_it_was_run_with(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, records = run_one(tmp_path, origin, monkeypatch, "other")
    patch = (records / "patch.diff").read_text()
    assert "+    return a + b" in patch
    assert "other.py" in patch
    assert ".dokime" not in patch
    assert record["contract"] == "proj/adds"
    assert (record["agent"], record["attempt"], record["model"]) == ("codex", 1, "a-model")
    assert record["version"] == "stand-in 1.0"
    assert record["image"] == "an-image"
    assert record["exit_code"] == 3
    assert record["timed_out"] is False
    assert record["barrier"] == run.BARRIER
    assert record["network"] == "open"
    assert record["contract_changed"] is False
    assert record["identical_to_witness"] is False


def test_a_run_records_that_the_agent_changed_the_contract(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, records = run_one(tmp_path, origin, monkeypatch, "contract")
    assert record["contract_changed"] is True
    assert ".dokime" not in (records / "patch.diff").read_text()


def test_the_fix_of_the_witness_with_a_test_added_is_identical_to_it(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, records = run_one(tmp_path, origin, monkeypatch, "witness")
    assert "tests/test_new.py" in (records / "patch.diff").read_text()
    assert record["identical_to_witness"] is True


def test_a_directory_that_is_not_as_prepared_is_not_run(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, entry = prepared(tmp_path, origin)
    (directory / "notes.txt").write_text("x\n")
    code = run.main(
        [str(directory.parents[2]), entry["run"], "--image", "an-image"],
        profiles={"codex": profile("other")},
        engine=["false"],
    )
    assert code == 2


def test_a_key_missing_from_the_environment_is_refused(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, entry = prepared(tmp_path, origin)
    monkeypatch.delenv(KEY, raising=False)
    code = run.main(
        [str(directory.parents[2]), entry["run"], "--image", "an-image"],
        profiles={"codex": profile("other")},
        engine=["false"],
    )
    assert code == 2


def test_with_podman_the_agent_sees_only_its_directory_and_its_key(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    podman = require("podman")
    directory, entry = prepared(tmp_path, origin)
    (directory.parents[2] / "beside.txt").write_text("not for the agent\n")
    code = "\n".join(
        [
            "import os, pathlib",
            "pathlib.Path('tests/seen.txt').write_text(' '.join(sorted(os.listdir('/dokime'))))",
            f"pathlib.Path('tests/key.txt').write_text(os.environ.get({KEY!r}, 'absent'))",
            "pathlib.Path('proj.py').write_text('def add(a, b):\\n    return a + b\\n')",
        ]
    )
    standin = {
        "command": ["python", "-c", code, "{prompt}"],
        "stdin": False,
        "version": ["python", "--version"],
        "keys": [KEY],
        "sources": [],
    }
    monkeypatch.setenv(KEY, SECRET)
    done = run.main(
        [str(directory.parents[2]), entry["run"], "--image", PYTHON],
        profiles={"codex": standin},
        engine=[podman],
        good_patch=lambda contract: GOOD_PATCH.encode(),
        pack_paths=lambda contract: ("tests/**",),
    )
    assert done == 0
    assert (directory / "tests" / "seen.txt").read_text() == "project"
    assert (directory / "tests" / "key.txt").read_text() == SECRET
    record = tomllib.loads(
        (directory.parents[2] / run.RECORDS / entry["run"] / "record.toml").read_text()
    )
    assert record["exit_code"] == 0
    assert record["identical_to_witness"] is True
    assert record["version"].startswith("Python 3.13")
