"""Rules for the whole suite: no outbound network, no API key, replay mode.

The patch is applied when pytest loads this file, before any test module is imported.
Loopback and Unix sockets stay open, because the web tests talk to a local server.
"""

import os
import socket
from typing import Any

import pytest

# A proxy often listens on loopback, so leaving it configured would leave a way out.
_PROXIES = {"http_proxy", "https_proxy", "all_proxy"}
_CLEARED = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "MR_MODEL_MODE", "MR_ROOT"}
for _name in list(os.environ):
    if _name in _CLEARED or _name.lower() in _PROXIES:
        del os.environ[_name]

_network_allowed = False
_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex
_getaddrinfo = socket.getaddrinfo
_LOCAL = {"127.0.0.1", "::1", "localhost"}


class NetworkBlocked(OSError):
    """A test tried to reach the network."""


def _check(host: object) -> None:
    if not _network_allowed and host not in _LOCAL:
        raise NetworkBlocked(f"tests may not reach the network: {host!r}")


def _guarded_connect(self: socket.socket, address: Any) -> None:
    if self.family != socket.AF_UNIX:
        _check(address[0])
    _connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: Any) -> int:
    if self.family != socket.AF_UNIX:
        _check(address[0])
    return _connect_ex(self, address)


def _guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    if host is not None:
        _check(host)
    return _getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
socket.getaddrinfo = _guarded_getaddrinfo


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    global _network_allowed
    _network_allowed = item.get_closest_marker("network") is not None
    if _network_allowed and os.environ.get("MR_NETWORK_TESTS") != "1":
        _network_allowed = False
        pytest.skip("needs network; set MR_NETWORK_TESTS=1 to run it")
