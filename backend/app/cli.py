"""Command-line administrative entrypoint for seeding fixed roles and demo knowledge."""

from __future__ import annotations

import argparse
import sys

from app.persistence.database import build_session_factory
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.seed import seed_fixed_roles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    seed_parser = subparsers.add_parser(
        "seed",
        help="Idempotently initialize the 5 fixed SRS roles and optional local demo data",
    )
    seed_parser.add_argument(
        "--with-demo-data",
        action="store_true",
        help="Also seed official help-channel and sample Tongji lecture entries for local demo",
    )
    args = parser.parse_args(argv)

    if args.command == "seed":
        session_factory = build_session_factory()
        with session_factory() as session:
            inserted = seed_fixed_roles(session)
            if args.with_demo_data:
                demo_stats = seed_demo_knowledge(session)
                print(
                    f"Seeded fixed roles (inserted={inserted}, total=5) "
                    f"and demo knowledge ({demo_stats})."
                )
            else:
                print(f"Seeded fixed roles (inserted={inserted}, total=5).")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
