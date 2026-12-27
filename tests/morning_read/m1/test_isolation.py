"""The suite runs with sockets blocked and no API key."""

import asyncio
import os
import socket
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest


def test_no_api_key_in_the_environment() -> None:
    assert "ANTHROPIC_API_KEY" not in os.environ


def test_outbound_connection_is_refused_before_it_starts() -> None:
    with socket.socket() as sock, pytest.raises(OSError, match="may not reach the network"):
        sock.connect(("192.0.2.1", 443))
    with pytest.raises(OSError, match="may not reach the network"):
        socket.create_connection(("192.0.2.1", 443), timeout=0.1)
    with pytest.raises(OSError, match="may not reach the network"):
        socket.getaddrinfo("example.invalid", 443)


def test_an_http_client_is_blocked_too_and_finds_no_proxy() -> None:
    assert not {"http_proxy", "https_proxy", "all_proxy"} & {name.lower() for name in os.environ}
    with (
        httpx.Client() as client,
        pytest.raises(httpx.ConnectError, match="may not reach the network"),
    ):
        client.get("https://example.invalid/")


def test_loopback_stays_open() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=1):
            pass


FAR = ("192.0.2.1", 9)
BLOCKED = "may not reach the network"


def test_a_message_without_a_connection_is_refused() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        with pytest.raises(OSError, match=BLOCKED):
            sock.sendto(b"x", FAR)
        with pytest.raises(OSError, match=BLOCKED):
            sock.sendto(b"x", 0, FAR)
        with pytest.raises(OSError, match=BLOCKED):
            sock.connect_ex(FAR)


@pytest.mark.skipif(not hasattr(socket.socket, "sendmsg"), reason="not on this system")
def test_a_message_in_parts_is_refused() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock,
        pytest.raises(OSError, match=BLOCKED),
    ):
        sock.sendmsg([b"x"], [], 0, FAR)


def test_older_lookups_are_refused() -> None:
    with pytest.raises(OSError, match=BLOCKED):
        socket.gethostbyname("example.invalid")
    with pytest.raises(OSError, match=BLOCKED):
        socket.gethostbyaddr("192.0.2.1")


def test_async_connections_are_refused() -> None:
    async def connect() -> None:
        await asyncio.open_connection(*FAR)

    async def send() -> None:
        loop = asyncio.get_running_loop()
        await loop.create_datagram_endpoint(asyncio.DatagramProtocol, remote_addr=FAR)

    for route in (connect, send):
        with pytest.raises(OSError, match=BLOCKED):
            asyncio.run(route())


@pytest.fixture
def guards(pytestconfig: pytest.Config) -> Any:
    path = Path(__file__).resolve().parents[1] / "conftest.py"
    return next(
        plugin
        for plugin in pytestconfig.pluginmanager.get_plugins()
        if getattr(plugin, "__file__", None) == str(path)
    )


def test_the_windows_event_loop_is_guarded_too(guards: Any) -> None:
    class Proactor:
        """The two calls of `asyncio.windows_events.IocpProactor` that raise no audit event."""

        def connect(self, conn: Any, address: Any) -> str:
            return "connected"

        def sendto(self, conn: Any, buf: bytes, flags: int = 0, addr: Any = None) -> str:
            return "sent"

    guards._guard_proactor(Proactor)
    conn = SimpleNamespace(family=socket.AF_INET)
    with pytest.raises(OSError, match=BLOCKED):
        Proactor().connect(conn, FAR)
    with pytest.raises(OSError, match=BLOCKED):
        Proactor().sendto(conn, b"x", 0, FAR)
    assert Proactor().connect(conn, ("127.0.0.1", 80)) == "connected"
    assert Proactor().sendto(conn, b"x", addr=("127.0.0.1", 80)) == "sent"


def test_the_block_works_where_unix_sockets_do_not_exist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    test_outbound_connection_is_refused_before_it_starts()
    test_loopback_stays_open()


def test_loopback_messages_and_local_servers_stay_open() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client,
    ):
        server.bind(("127.0.0.1", 0))
        server.settimeout(2)
        client.sendto(b"hello", server.getsockname())
        assert server.recv(5) == b"hello"

    async def talk() -> bytes:
        async def greet(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            writer.write(b"hello")
            writer.close()

        async with await asyncio.start_server(greet, "localhost", 0) as local:
            host, port = local.sockets[0].getsockname()[:2]
            reader, writer = await asyncio.open_connection(host, port)
            text = await reader.read()
            writer.close()
            return text

    assert asyncio.run(talk()) == b"hello"
