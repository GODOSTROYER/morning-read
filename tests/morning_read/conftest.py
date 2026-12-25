"""Rules for the whole suite: no outbound network, no API key, replay mode.

The block is in place when pytest loads this file, before any test module is imported.
Loopback and Unix sockets stay open, because the web tests talk to a local server. The block
covers this process only: a program that a test starts is not covered.
"""

import os
import socket
import sys
from typing import Any

import pytest

# A proxy often listens on loopback, so leaving it configured would leave a way out.
_PROXIES = {"http_proxy", "https_proxy", "all_proxy"}
_CLEARED = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "MR_MODEL_MODE", "MR_ROOT"}
for _name in list(os.environ):
    if _name in _CLEARED or _name.lower() in _PROXIES:
        del os.environ[_name]

_network_allowed = False
_LOCAL = {"127.0.0.1", "::1", "localhost"}
_SENDS = {"socket.connect", "socket.sendto", "socket.sendmsg"}
_LOOKUPS = {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"}


class NetworkBlocked(OSError):
    """A test tried to reach the network."""


def _check(host: object) -> None:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not _network_allowed and host not in _LOCAL:
        raise NetworkBlocked(f"tests may not reach the network: {host!r}")


def _check_address(sock: Any, address: Any) -> None:
    # Windows has no AF_UNIX.
    unix = getattr(socket, "AF_UNIX", None)
    if address is not None and (unix is None or sock.family != unix):
        _check(address[0])


def _audit(event: str, args: tuple[Any, ...]) -> None:
    """Python reports every connection, message and lookup here before it is made."""
    if event in _SENDS:
        _check_address(args[0], args[1])
    elif event in _LOOKUPS and args[0] is not None:
        _check(args[0])


def _guard_proactor(proactor: Any) -> None:
    """Windows only: asyncio connects and sends there without telling the audit hook."""
    connect, sendto = proactor.connect, proactor.sendto

    def guarded_connect(self: Any, conn: Any, address: Any) -> Any:
        _check_address(conn, address)
        return connect(self, conn, address)

    def guarded_sendto(self: Any, conn: Any, buf: Any, flags: int = 0, addr: Any = None) -> Any:
        _check_address(conn, addr)
        return sendto(self, conn, buf, flags, addr)

    proactor.connect, proactor.sendto = guarded_connect, guarded_sendto


sys.addaudithook(_audit)
if sys.platform == "win32":
    from asyncio import windows_events

    _guard_proactor(windows_events.IocpProactor)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    global _network_allowed
    _network_allowed = item.get_closest_marker("network") is not None
    if _network_allowed and os.environ.get("MR_NETWORK_TESTS") != "1":
        _network_allowed = False
        pytest.skip("needs network; set MR_NETWORK_TESTS=1 to run it")
