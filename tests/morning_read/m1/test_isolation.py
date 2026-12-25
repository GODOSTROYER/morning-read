"""The suite runs with sockets blocked and no API key."""

import os
import socket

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
