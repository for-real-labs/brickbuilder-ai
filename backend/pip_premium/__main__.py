"""Design a LEGO model locally with Pip Premium."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from .agent import UPPER_TARGET, run
from .export import export
from .geometry import Library
from .references import Shelf, placement_text
from .tools import Studio
from .workspace import validate


def main():
    from anthropic import Anthropic

    parser = argparse.ArgumentParser(prog="python -m pip_premium", description=__doc__)
    parser.add_argument("prompt")
    parser.add_argument(
        "--ref", nargs=3, action="append", default=[], metavar=("NAME", "FILE", "DESCRIPTION")
    )
    parser.add_argument("--library", type=Path, help="Directory of searchable MPD and LDR sets")
    parser.add_argument("--ldraw", type=Path, default=Path.home() / "ldraw")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--budget", type=Decimal, help="Enforce a strict spending ceiling in USD")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Local design sandbox requires macOS")
    if args.budget is not None and (not args.budget.is_finite() or not 0 < args.budget <= UPPER_TARGET):
        parser.error("Budget must be positive and at most $1.50")
    references, descriptions = {}, {}
    for name, source, description in args.ref:
        path = validate(f"refs/{name}.mpd")
        references[path] = placement_text(Path(source).read_text())
        descriptions[path] = description
    shelf = Shelf(args.library) if args.library else None
    studio = Studio(Library(args.ldraw), references, descriptions, shelf, prompt=args.prompt)
    args.out.mkdir(mode=0o700, parents=True)
    with Anthropic(max_retries=0, timeout=1200, base_url="https://api.anthropic.com") as client:
        run(client, studio, args.prompt, args.out, args.budget)
    if not studio.published:
        sys.exit("No final model. Check events and any saved draft.")
    export(args.out, studio, studio.published[0])


if __name__ == "__main__":
    main()
