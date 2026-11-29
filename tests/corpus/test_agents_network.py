# SDD-EARS: CORPUS-149 CORPUS-151
"""The network of a run of R3: with `api-only`, the agent is on an internal network whose only way
out is the proxy, whose log the run keeps; with `open`, no network or proxy is made."""

from pathlib import Path

import pytest

from tests.corpus.agents import run
from tests.corpus.test_agents_prepare import origin
from tests.corpus.test_agents_run import agent_call, calls, run_one

__all__ = ["origin"]


def test_an_api_only_run_has_the_proxy_as_its_only_way_out(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, records = run_one(tmp_path, origin, monkeypatch, "other")
    made = calls(tmp_path)
    (internal,) = [c[-1] for c in made if c[:3] == ["network", "create", "--internal"]]
    (outside,) = [c[-1] for c in made if c[:2] == ["network", "create"] and "--internal" not in c]
    (proxy,) = [c for c in made if c[0] == "run" and "-d" in c]
    name = proxy[proxy.index("--name") + 1]
    assert proxy[proxy.index("--network") + 1] == outside
    assert ["network", "connect", internal, name] in made
    assert proxy[-3:] == ["/dokime/proxy.py", str(run.PROXY_PORT), "api.example"]
    agent = agent_call(tmp_path)
    assert agent[agent.index("--network") + 1] == internal
    assert f"HTTPS_PROXY=http://10.0.0.2:{run.PROXY_PORT}" in agent
    assert made.index(agent) < made.index(["rm", "-f", name])
    assert made[-2:] == [["network", "rm", internal], ["network", "rm", outside]]
    assert record["network"] == "api-only"
    assert (records / "proxy.log").read_text().endswith("allowed api.example:443\n")


def test_an_open_run_makes_no_network_and_is_recorded_as_open(
    tmp_path: Path, origin: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, record, records = run_one(tmp_path, origin, monkeypatch, "other", "--network", "open")
    assert [c for c in calls(tmp_path) if c[0] == "network" or "-d" in c] == []
    assert "--network" not in agent_call(tmp_path)
    assert (record["network"], record["hosts"]) == ("open", [])
    assert not (records / "proxy.log").exists()
