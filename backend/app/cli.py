"""Command-line administrative entrypoint for seeding fixed roles."""

from __future__ import annotations

import argparse
import sys

from app.persistence.database import build_session_factory
from app.persistence.seed import seed_fixed_roles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("seed", help="Idempotently initialize the 5 fixed SRS roles")
    args = parser.parse_args(argv)

    if args.command == "seed":
        session_factory = build_session_factory()
        with session_factory() as session:
            inserted = seed_fixed_roles(session)
        print(f"Seeded fixed roles (inserted={inserted}, total=5).")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
