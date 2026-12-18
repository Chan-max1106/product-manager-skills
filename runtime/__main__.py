"""Run from the skill root with python -m runtime --help."""

import argparse
import json
import sys
from pathlib import Path

from .report import verify
from .runner import private_root, replay, run, watch
from .store import query


def main():
    p = argparse.ArgumentParser(description="Competitive research · v8.0")
    p.add_argument("--root", default=str(Path.home() / ".pm-research-v8"))
    sub = p.add_subparsers(dest="command", required=True)
    for command in ("run", "watch"):
        s = sub.add_parser(command)
        s.add_argument("request", type=Path)
        if command == "watch":
            s.add_argument("--event-id")
    for command in ("verify", "replay"):
        sub.add_parser(command).add_argument("folder", type=Path)
    for command in ("query", "changes"):
        s = sub.add_parser(command)
        s.add_argument("--product", default="")
        s.add_argument("--kind")
        s.add_argument("--as-of", default="9999")
        s.add_argument("--since", default="")
    args = p.parse_args()
    root = Path(args.root)
    if args.command in ("run", "watch"):
        r = json.loads(args.request.read_text(encoding="utf-8-sig"))
        out = run(r, root) if args.command == "run" else watch(r, root, args.event_id)
    elif args.command == "verify":
        out = verify(args.folder)
    elif args.command == "replay":
        out = replay(root, args.folder)
    else:
        out = query(
            private_root(root),
            args.product,
            args.kind,
            args.as_of,
            args.since,
            args.command == "changes",
        )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if isinstance(out, dict) and out.get("status") in ("BLOCKED", "NEEDS_CONTEXT"):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print("Invalid input or failed verification:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
