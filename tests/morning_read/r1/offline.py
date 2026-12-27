"""Run a command where the only network is loopback: `python offline.py COMMAND...`.

Uses a Linux network namespace (`unshare -n`), so nothing the command starts, the browser
included, has a way out. Where the system allows none, it says so and runs the command as it is;
the test that checks for the namespace is then skipped. With `MR_R1_URL` set, the command already
runs beside the container and is left alone.

On Windows the command runs as a child process and its exit code is passed on. That path is tested
by standing in for Windows (`tests/morning_read/m8/test_audit.py`).
"""

from __future__ import annotations

import os
import shutil
import socket
import struct
import subprocess
import sys

ENTERED = "MR_OFFLINE"
WINDOWS = os.name == "nt"
"""There `exec` starts a new process and ends this one at once with success."""


def raise_loopback() -> None:
    """`ip link set lo up`, without needing `ip`."""
    import fcntl

    with socket.socket() as handle:
        name = struct.pack("16sH14x", b"lo", 0)
        flags = struct.unpack("16sH14x", fcntl.ioctl(handle, 0x8913, name))[1]
        fcntl.ioctl(handle, 0x8914, struct.pack("16sH14x", b"lo", flags | 1))


def main(command: list[str]) -> int:
    # Only this script sets it, and only on its way into a namespace, which Windows never has.
    if os.environ.get(ENTERED) == "1" and not WINDOWS:
        raise_loopback()
        os.execvp(command[0], command)
    unshare = shutil.which("unshare")
    apart = [unshare or "unshare", "-rn"]
    if os.environ.get("MR_R1_URL"):
        print("offline: using the app at MR_R1_URL")
    elif unshare and subprocess.run([*apart, "true"], capture_output=True).returncode == 0:
        print("offline: in a network namespace with loopback only", flush=True)
        os.environ[ENTERED] = "1"
        os.execv(unshare, [*apart, sys.executable, __file__, *command])
    else:
        print("offline: NO network namespace here; outbound network is not blocked", flush=True)
    if WINDOWS:
        # Windows searches the parent application's folder before PATH. Resolve the executable
        # first so a virtual environment's Python stays active in the child process.
        executable = shutil.which(command[0]) or command[0]
        return subprocess.run([executable, *command[1:]]).returncode
    os.execvp(command[0], command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
