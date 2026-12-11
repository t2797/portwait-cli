"""Wait for a TCP port to accept connections using capped backoff."""
from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class WaitResult:
    """Outcome of a single wait_for_port call."""

    ok: bool
    attempts: int
    elapsed: float
    last_error: str | None = None

    @property
    def verdict(self) -> str:
        return "open" if self.ok else "timeout"


def probe(host: str, port: int, connect_timeout: float = 1.0) -> tuple[bool, str | None]:
    """Try one connect to host:port and report whether it was accepted."""
    if not 0 < port < 65536:
        raise ValueError(f"port out of range: {port}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(connect_timeout)
        try:
            sock.connect((host, port))
        except OSError as exc:
            return False, exc.strerror or exc.__class__.__name__
    return True, None


def next_delay(current: float, cap: float, factor: float = 1.5) -> float:
    """Grow the sleep interval but never past the cap."""
    if current <= 0 or cap <= 0:
        raise ValueError("interval and cap must be positive")
    return min(cap, current * factor)


def wait_for_port(
    host: str,
    port: int,
    timeout: float = 30.0,
    interval: float = 0.5,
    cap: float = 5.0,
    connect_timeout: float = 1.0,
    probe_fn: Callable[[str, int, float], tuple[bool, str | None]] = probe,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> WaitResult:
    """Poll host:port until it accepts a connection or the deadline passes."""
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if interval <= 0 or cap <= 0:
        raise ValueError("interval and cap must be positive")
    if interval > cap:
        raise ValueError("interval must not exceed cap")
    start = clock()
    delay = interval
    attempts = 0
    last_error: str | None = None
    while True:
        attempts += 1
        ok, last_error = probe_fn(host, port, connect_timeout)
        if ok:
            return WaitResult(True, attempts, clock() - start, None)
        remaining = timeout - (clock() - start)
        if remaining <= 0:
            return WaitResult(False, attempts, clock() - start, last_error)
        sleep(min(delay, remaining))
        delay = next_delay(delay, cap)
