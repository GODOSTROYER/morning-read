"""One request to each host the build needs, before anything depends on it."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Final, Literal

import httpx

USER_AGENT: Final = "morning-read/0.1"
HOSTS: Final = (
    "boards-api.greenhouse.io",
    "api.lever.co",
    "api.ashbyhq.com",
    "cdn.playwright.dev",
)


@dataclass(frozen=True)
class HostCheck:
    status: Literal["reachable", "blocked"]
    detail: str


def check_hosts(client: httpx.Client) -> dict[str, HostCheck]:
    """Any reply at all, even a 404, means that the host can be reached."""
    results = {}
    for host in HOSTS:
        try:
            reply = client.get(f"https://{host}/", headers={"User-Agent": USER_AGENT})
            results[host] = HostCheck("reachable", f"HTTP {reply.status_code}")
        except httpx.HTTPError as error:
            results[host] = HostCheck("blocked", f"{type(error).__name__}: {error}")
    return results


def report(results: dict[str, HostCheck], checked_on: str) -> str:
    hosts = {host: check.status for host, check in results.items()}
    return json.dumps({"checked_on": checked_on, "hosts": hosts}, indent=2, sort_keys=True) + "\n"
