"""The proxy of a run of R3 whose network is limited to the hosts of the API (CORPUS-150).

    python proxy.py PORT HOST...

listens on PORT and serves only `CONNECT HOST:443` for the hosts given, tunnelling the bytes
without reading them; it answers any other request with 403. It writes one line for each request,
`allowed <target>` or `denied <request line>`, so the record of a run lists every connection that
the agent tried. It runs with the standard library alone, in the image of the agents.
"""

import asyncio
import sys
from collections.abc import Sequence

PORT = 443
"""The one port that a CONNECT may ask for."""
LIMIT = 8192
"""The largest head of a request that is read."""


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


def target_of(head: bytes, hosts: Sequence[str]) -> tuple[str, int] | None:
    """The host and port that a request asks for, when it is a CONNECT to an allowed host."""
    words = head.split(b"\r\n", 1)[0].decode("latin-1").split()
    if len(words) != 3 or words[0] != "CONNECT":
        return None
    host, _, port = words[1].rpartition(":")
    if host.lower() not in hosts or port != str(PORT):
        return None
    return host.lower(), PORT


async def _serve(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, hosts: Sequence[str]
) -> None:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
        writer.close()
        return
    line = head.split(b"\r\n", 1)[0].decode("latin-1")
    target = target_of(head, hosts)
    if target is None:
        print(f"denied {line}", flush=True)
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    try:
        upstream_reader, upstream_writer = await asyncio.open_connection(*target)
    except OSError as error:
        print(f"failed {line}: {error}", flush=True)
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    print(f"allowed {target[0]}:{target[1]}", flush=True)
    writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await writer.drain()
    await asyncio.gather(_pipe(reader, upstream_writer), _pipe(upstream_reader, writer))


async def serve(port: int, hosts: Sequence[str]) -> asyncio.Server:
    """Start the proxy on `port` for the hosts given."""
    allowed = [host.lower() for host in hosts]
    server = await asyncio.start_server(
        lambda r, w: _serve(r, w, allowed),
        host="0.0.0.0",  # noqa: S104 - the proxy is reached from the internal network only
        port=port,
        limit=LIMIT,
    )
    print(f"listening {port} for {' '.join(allowed)}", flush=True)
    return server


async def _main(port: int, hosts: Sequence[str]) -> None:
    async with await serve(port, hosts) as server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(_main(int(sys.argv[1]), sys.argv[2:]))
