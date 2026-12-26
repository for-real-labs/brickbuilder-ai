"""Run one local Premium evaluation with the bundled reference archive."""

import argparse
from pathlib import Path

from anthropic import Anthropic
from src.utils.parts_inventory import parse_inventory

from .jobs import photo, run_job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--arm", choices=("baseline", "candidate", "sculpt"), default="candidate")
    parser.add_argument("--photo", type=Path, action="append", default=[])
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--max-parts", type=int)
    parser.add_argument("--larger-parts", action="store_true")
    args = parser.parse_args()
    inventory = parse_inventory(args.inventory.name, args.inventory.read_bytes()) if args.inventory else None
    with Anthropic(max_retries=0, timeout=1200, base_url="https://api.anthropic.com") as client:
        result = run_job(
            client,
            args.out,
            args.arm,
            args.prompt,
            photos=list(map(photo, args.photo)),
            inventory=inventory,
            max_parts=args.max_parts,
            larger_parts=args.larger_parts,
        )
    if not result["approved"]:
        parser.exit(1, "No approved result. Check the ledger, events and any draft.\n")


if __name__ == "__main__":
    main()
