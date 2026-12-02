"""CLI entry point: python -m deeppyro.desktop (or the deeppyro-desktop script).

Without --probe this opens the desktop window and serves until the window is
closed. --probe boots the same loopback host headlessly, prints the tokenized
URL and exits, which is what the packaged binary self-check runs.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from deeppyro.desktop.app import probe, run


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for the desktop product."""
    parser = argparse.ArgumentParser(
        prog="deeppyro-desktop",
        description="DeepPyro desktop: a native window hosting the loopback web UI.",
    )
    parser.add_argument("--cwd", default=".", help="workspace directory the session runs in")
    parser.add_argument(
        "--session", default=None, help="resume this native session id instead of creating one"
    )
    parser.add_argument("--provider", default=None, help="provider override for a new session")
    parser.add_argument("--model", default=None, help="model override for a new session")
    parser.add_argument("--port", type=int, default=0, help="port (0 chooses a free loopback port)")
    parser.add_argument("--debug", action="store_true", help="enable pywebview debug mode")
    parser.add_argument(
        "--probe", action="store_true", help="start the host without a window, print the URL and exit"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and open the desktop window (or run the headless probe)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    common = {
        "cwd": args.cwd,
        "session_id": args.session,
        "provider": args.provider,
        "model": args.model,
        "port": args.port,
    }
    if args.probe:
        return probe(**common)
    return run(**common, debug=args.debug)


if __name__ == "__main__":
    raise SystemExit(main())
