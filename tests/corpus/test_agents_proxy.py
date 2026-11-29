# SDD-EARS: CORPUS-150
"""The proxy of a run whose network is limited to the host of the API: it tunnels a CONNECT to an
allowed host and refuses anything else, writing one line for each request."""

import asyncio

import pytest

from tests.corpus.agents import proxy


async def _echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    writer.write(await reader.read(100))
    await writer.drain()
    writer.close()


async def _ask(port: int, request: bytes, then: bytes = b"") -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request)
    await writer.drain()
    answer = await reader.readuntil(b"\r\n\r\n")
    if then and answer.startswith(b"HTTP/1.1 200"):
        writer.write(then)
        await writer.drain()
        answer += await reader.read(100)
    writer.close()
    return answer


async def _scenario(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    upstream = await asyncio.start_server(_echo, "127.0.0.1", 0)
    monkeypatch.setattr(proxy, "PORT", upstream.sockets[0].getsockname()[1])
    port_of_upstream = proxy.PORT
    server = await proxy.serve(0, ["localhost"])
    port = server.sockets[0].getsockname()[1]
    answers = [
        await _ask(port, f"CONNECT LOCALHOST:{port_of_upstream} HTTP/1.1\r\n\r\n".encode(), b"hi"),
        await _ask(port, b"CONNECT pypi.org:443 HTTP/1.1\r\n\r\n"),
        await _ask(port, b"CONNECT localhost:22 HTTP/1.1\r\n\r\n"),
        await _ask(port, b"GET http://localhost/ HTTP/1.1\r\nHost: localhost\r\n\r\n"),
    ]
    server.close()
    upstream.close()
    return answers


def test_only_a_connect_to_an_allowed_host_and_port_is_let_through(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allowed, other_host, other_port, plain = asyncio.run(_scenario(monkeypatch))
    assert allowed == b"HTTP/1.1 200 Connection Established\r\n\r\nhi"
    for refused in (other_host, other_port, plain):
        assert refused.startswith(b"HTTP/1.1 403 Forbidden\r\n")
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == [
        f"allowed localhost:{proxy.PORT}",
        "denied CONNECT pypi.org:443 HTTP/1.1",
        "denied CONNECT localhost:22 HTTP/1.1",
        "denied GET http://localhost/ HTTP/1.1",
    ]


def test_the_proxy_needs_only_the_standard_library() -> None:
    source = proxy.__file__
    with open(source) as handle:
        imported = [line.split()[1] for line in handle if line.startswith(("import ", "from "))]
    assert set(imported) <= {"asyncio", "sys", "collections.abc"}
