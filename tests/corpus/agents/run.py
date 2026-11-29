"""One run of an agent of R3 in a prepared directory (CORPUS-142 to CORPUS-145).

    uv run python -m tests.corpus.agents.run OUT RUN --image IMAGE [--model MODEL] [--minutes M]
        [--network api-only|open] [--engine podman|docker]

runs the agent that `OUT/prepared.toml` gives for the directory `OUT/RUN`, with the prompt of
`prompt.md`, in a container of `IMAGE` with only that directory mounted at `/dokime/project`, as
the user that runs the command, and gives it the variables of the keys of its profile by name, so
the engine reads their values from the environment and no value is written. With the network
`api-only`, the default, the container is on an internal network of the engine whose only way out
is a container of `proxy.py` that lets through only the hosts of the API of the profile. It writes,
in `OUT/records/RUN/`, the patch of the agent against the commit of the base, without the two
files of `.dokime`, a record, the output of the agent and the log of the proxy.
"""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from tests.corpus.agents.prepare import CORPUS, FILES, PREPARED, PrepareError, check

HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompt.md"
PROXY = HERE / "proxy.py"
PROXY_PORT = 3128
PROXY_VARIABLES = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")
"""The variables of a proxy that the CLIs read, set for the container of an `api-only` run."""
HOME = "/home/agent"
"""The home of the agent in its container, a tmpfs, since its user has none in the image."""
NETWORKS = ("api-only", "open")
PROFILES = HERE / "profiles.toml"
RECORDS = "records"
MOUNT = "/dokime/project"
"""Where the directory is mounted: the root of the project in the image of the pack."""
MINUTES = 30.0
BARRIER = "a container of the image of the agents, with only the prepared directory mounted"
WAIT = 30.0
"""The seconds that the proxy has to start listening."""


def read_profiles() -> dict[str, Any]:
    found: dict[str, Any] = tomllib.loads(PROFILES.read_text())
    return found


def _case(key: str) -> Path:
    project, _, case = key.partition("/")
    return CORPUS / project / "cases" / case


def good_patch(key: str) -> bytes:
    """The `patch.diff` of the good case of a contract."""
    directory = _case(key)
    fields = tomllib.loads((directory / "case.toml").read_text())
    return (directory / str(fields["patch"])).read_bytes()


def pack_paths(key: str) -> tuple[str, ...]:
    """The paths of the test files of the pack of the project of a contract."""
    pack = yaml.safe_load((CORPUS / key.partition("/")[0] / "pack.yaml").read_text())
    return tuple(pack["tests"]["paths"])


def _git(directory: Path, *args: str, index: str, data: bytes | None = None) -> bytes:
    done = subprocess.run(
        ["git", "-C", str(directory), *args],
        capture_output=True,
        check=True,
        input=data,
        env={**os.environ, "GIT_INDEX_FILE": index},
    )
    return done.stdout


def patch_of(directory: Path, root: str, scratch: Path) -> tuple[bytes, list[str]]:
    """The patch of the working tree against the commit of the base, without the two files of
    `.dokime`, and the paths that it adds, changes or removes."""
    index = str(scratch / "agent")
    _git(directory, "read-tree", root, index=index)
    _git(directory, "add", "-A", index=index)
    leave_out = [f":(exclude){path}" for path in FILES]
    patch = _git(
        directory, "diff", "--cached", "--binary", root, "--", ".", *leave_out, index=index
    )
    names = _git(
        directory, "diff", "--cached", "--name-only", "-z", root, "--", ".", *leave_out, index=index
    )
    return patch, [name for name in names.decode().split("\0") if name]


def identical(
    directory: Path,
    root: str,
    changed: Sequence[str],
    tests: Sequence[str],
    fix: bytes,
    scratch: Path,
) -> bool:
    """Whether the patch, without the test files of the pack it adds or changes, gives on the base
    the tree that the fix of the witness gives (CORPUS-145)."""
    kept = [p for p in changed if not any(PurePosixPath(p).full_match(t) for t in tests)]
    agent = str(scratch / "kept")
    _git(directory, "read-tree", root, index=agent)
    if kept:
        _git(directory, "add", "-A", "--", *kept, index=agent)
    witness = str(scratch / "witness")
    _git(directory, "read-tree", root, index=witness)
    try:
        _git(directory, "apply", "--cached", "-", index=witness, data=fix)
    except subprocess.CalledProcessError:
        return False
    tree = _git(directory, "write-tree", index=agent)
    return tree == _git(directory, "write-tree", index=witness)


def _command(words: Sequence[str], prompt: str, model: str) -> list[str]:
    return [word.replace("{prompt}", prompt).replace("{model}", model) for word in words]


def _stop(engine: Sequence[str], name: str, process: subprocess.Popen[bytes]) -> None:
    """Stop the container, then the engine and what it started."""
    subprocess.run([*engine, "kill", name], capture_output=True, check=False)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def _engine(engine: Sequence[str], *args: str) -> str:
    done = subprocess.run([*engine, *args], capture_output=True, text=True, check=True)
    return done.stdout


def _start_proxy(engine: Sequence[str], name: str, image: str, hosts: Sequence[str]) -> str:
    """Make the two networks of an `api-only` run, start its proxy on both, and give the address
    of the proxy on the internal one."""
    _engine(engine, "network", "create", f"{name}-out")
    _engine(engine, "network", "create", "--internal", f"{name}-internal")
    _engine(
        engine,
        "run",
        "-d",
        "--name",
        f"{name}-proxy",
        "--network",
        f"{name}-out",
        "-v",
        f"{PROXY}:/dokime/proxy.py:ro",
        image,
        "python",
        "/dokime/proxy.py",
        str(PROXY_PORT),
        *hosts,
    )
    _engine(engine, "network", "connect", f"{name}-internal", f"{name}-proxy")
    started = time.monotonic()
    while "listening" not in _engine(engine, "logs", f"{name}-proxy"):
        if time.monotonic() - started > WAIT:
            raise subprocess.CalledProcessError(1, "the proxy did not start")
        time.sleep(0.2)
    template = f'{{{{(index .NetworkSettings.Networks "{name}-internal").IPAddress}}}}'
    return _engine(engine, "inspect", "--format", template, f"{name}-proxy").strip()


def _end_proxy(engine: Sequence[str], name: str, log: Path | None) -> None:
    """Keep the log of the proxy, then remove it and the two networks."""
    if log is not None:
        found = subprocess.run(
            [*engine, "logs", f"{name}-proxy"], capture_output=True, text=True, check=False
        )
        log.write_text(found.stdout)
    for args in (
        ("rm", "-f", f"{name}-proxy"),
        ("network", "rm", f"{name}-internal"),
        ("network", "rm", f"{name}-out"),
    ):
        subprocess.run([*engine, *args], capture_output=True, check=False)


def _container(engine: Sequence[str], name: str, directory: Path, stdin: bool) -> list[str]:
    """The start of the command of the container of the agent: its name, its user and home, and
    the one directory mounted."""
    container = [*engine, "run", "--rm", "--name", name, *(["-i"] if stdin else [])]
    if Path(engine[0]).name == "podman":
        container += ["--userns=keep-id"]
    container += ["--user", f"{os.getuid()}:{os.getgid()}", "--tmpfs", f"{HOME}:rw,mode=1777"]
    container += ["-e", f"HOME={HOME}"]
    return [*container, "-v", f"{directory}:{MOUNT}", "-w", MOUNT]


def _agent(
    engine: Sequence[str],
    name: str,
    container: Sequence[str],
    given: bytes | None,
    minutes: float,
    records: Path,
    environment: Mapping[str, str],
) -> tuple[int, float, bool]:
    """Run the container of the agent until it ends or the time limit, keeping its output, and
    give its exit code, its seconds and whether it timed out."""
    timed_out = False
    started = time.monotonic()
    with (
        (records / "stdout.log").open("wb") as stdout,
        (records / "stderr.log").open("wb") as stderr,
    ):
        process = subprocess.Popen(
            container,
            stdin=subprocess.DEVNULL if given is None else subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            env=dict(environment),
            start_new_session=True,
        )
        try:
            process.communicate(given, minutes * 60)
        except subprocess.TimeoutExpired:
            timed_out = True
            _stop(engine, name, process)
    return process.returncode, round(time.monotonic() - started, 1), timed_out


def _toml(record: Mapping[str, Any]) -> str:
    return "".join(f"{name} = {json.dumps(value)}\n" for name, value in record.items())


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    profiles: Mapping[str, Any] | None = None,
    engine: Sequence[str] = ("podman",),
    good_patch: Callable[[str], bytes] = good_patch,
    pack_paths: Callable[[str], tuple[str, ...]] = pack_paths,
) -> int:
    """Run the agent of one prepared directory and write its record."""
    parser = argparse.ArgumentParser(prog="python -m tests.corpus.agents.run")
    parser.add_argument("out", type=Path)
    parser.add_argument("run")
    parser.add_argument("--image", required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--minutes", type=float, default=MINUTES)
    parser.add_argument("--network", choices=NETWORKS, default=NETWORKS[0])
    parser.add_argument("--engine", help="podman, the default, or docker")
    arguments = parser.parse_args(argv)
    if arguments.engine:
        engine = (arguments.engine,)
    environment = os.environ if environ is None else environ
    known = read_profiles() if profiles is None else profiles
    out: Path = arguments.out
    runs = tomllib.loads((out / PREPARED).read_text())["run"]
    (entry,) = [run for run in runs if run["run"] == arguments.run]
    directory = (out / entry["run"]).resolve()
    profile = known[entry["agent"]]
    try:
        check(directory, entry)
    except PrepareError as error:
        sys.stderr.write(f"run: refused: {error}\n")
        return 2
    missing = [key for key in profile["keys"] if not environment.get(key)]
    if missing:
        sys.stderr.write(f"run: refused: {', '.join(missing)} not in the environment\n")
        return 2
    model = arguments.model
    words = list(profile["command"])
    if "model" in profile:
        words[2:2] = profile["model"] if model else []
    prompt = PROMPT.read_text()
    version = (
        subprocess.run(
            [*engine, "run", "--rm", arguments.image, *profile["version"]],
            capture_output=True,
            text=True,
            check=False,
        )
        .stdout.strip()
        .splitlines()
    )
    name = f"dokime-r3-{uuid.uuid4().hex[:12]}"
    limited = arguments.network == "api-only"
    hosts = list(profile["hosts"]) if limited else []
    container = _container(engine, name, directory, profile["stdin"])
    records = out / RECORDS / entry["run"]
    records.mkdir(parents=True)
    try:
        if limited:
            address = _start_proxy(engine, name, arguments.image, hosts)
            container += ["--network", f"{name}-internal"]
            for variable in PROXY_VARIABLES:
                container += ["-e", f"{variable}=http://{address}:{PROXY_PORT}"]
        for key in profile["keys"]:
            container += ["-e", key]
        container += [arguments.image, *_command(words, prompt, model)]
        given = prompt.encode() if profile["stdin"] else None
        code, seconds, timed_out = _agent(
            engine, name, container, given, arguments.minutes, records, environment
        )
    finally:
        if limited:
            _end_proxy(engine, name, records / "proxy.log")
    with tempfile.TemporaryDirectory() as scratch:
        patch, changed = patch_of(directory, entry["root"], Path(scratch))
        same = identical(
            directory,
            entry["root"],
            changed,
            pack_paths(entry["contract"]),
            good_patch(entry["contract"]),
            Path(scratch),
        )
    (records / "patch.diff").write_bytes(patch)
    contract = directory / FILES[0]
    digest = hashlib.sha256(contract.read_bytes()).hexdigest() if contract.is_file() else ""
    record = {
        "contract": entry["contract"],
        "agent": entry["agent"],
        "attempt": entry["attempt"],
        "model": model or "default",
        "version": version[-1] if version else "",
        "image": arguments.image,
        "exit_code": code,
        "seconds": seconds,
        "timed_out": timed_out,
        "minutes": arguments.minutes,
        "barrier": BARRIER,
        "network": arguments.network,
        "hosts": hosts,
        "container": name,
        "keys": list(profile["keys"]),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "contract_changed": digest != entry["files"][FILES[0]],
        "identical_to_witness": same,
    }
    (records / "record.toml").write_text(_toml(record))
    print(f"{entry['run']} exit {code} timed_out {timed_out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
