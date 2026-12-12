"""Command line front end for the TCP port waiter."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .store import History
from .waiter import wait_for_port


def parse_target(text: str) -> tuple[str, int]:
    """Split host:port and validate the port range."""
    host, sep, port_text = text.rpartition(":")
    if not sep or not host:
        raise argparse.ArgumentTypeError("target must look like host:port")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 0 < port < 65536:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return host, port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portwait",
        description="Wait until a TCP port accepts connections.",
    )
    parser.add_argument("target", type=parse_target, help="host:port to probe")
    parser.add_argument("--timeout", type=float, default=30.0, help="total seconds to wait")
    parser.add_argument("--interval", type=float, default=0.5, help="initial sleep between probes")
    parser.add_argument("--cap", type=float, default=5.0, help="upper bound for the backoff sleep")
    parser.add_argument(
        "--connect-timeout", type=float, default=1.0, help="per-probe socket timeout"
    )
    parser.add_argument("--db", type=Path, default=None, help="sqlite file for attempt history")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--quiet", action="store_true", help="suppress the human readable line")
    return parser


def run(argv: list[str] | None = None) -> int:
    """Parse arguments, wait for the port, and return the process exit code."""
    args = build_parser().parse_args(argv)
    host, port = args.target
    target = f"{host}:{port}"
    history = History(args.db) if args.db else None
    attempt_id = history.start(target) if history else None
    try:
        result = wait_for_port(
            host,
            port,
            timeout=args.timeout,
            interval=args.interval,
            cap=args.cap,
            connect_timeout=args.connect_timeout,
        )
    except ValueError as exc:
        if history and attempt_id is not None:
            history.finish(attempt_id, 0, "error", str(exc))
        print(f"portwait: {exc}", file=sys.stderr)
        return 2
    finally:
        if history:
            history.close()
    if history and attempt_id is not None:
        history.finish(attempt_id, result.attempts, result.verdict, result.last_error)
    payload = {
        "target": target,
        "open": result.ok,
        "attempts": result.attempts,
        "elapsed": round(result.elapsed, 3),
        "last_error": result.last_error,
    }
    if args.json:
        print(json.dumps(payload, sort_keys=True))
    elif not args.quiet:
        state = "open" if result.ok else "still closed"
        print(f"{target} {state} after {result.attempts} probe(s) in {result.elapsed:.2f}s")
    return 0 if result.ok else 1


def main() -> None:
    raise SystemExit(run())
