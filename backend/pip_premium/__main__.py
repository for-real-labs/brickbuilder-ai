"""Design a LEGO model locally with Pip Premium."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from . import agent, refinement
from .builder_store import BuilderStore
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
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--library", type=Path, help="Directory of searchable MPD and LDR sets")
    source.add_argument("--omr", action="store_true", help="Use the web catalog and verify downloads from LDraw")
    parser.add_argument("--ldraw", type=Path, default=Path.home() / "ldraw")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--refine", action="store_true", help="Use the web method with Opus visual review")
    parser.add_argument("--trial", action="store_true", help="Allow an explicit local budget above the default")
    parser.add_argument("--recipe-library", type=Path, help="Private directory for reusable, validated builders")
    parser.add_argument("--budget", type=Decimal, help="Total USD cap, including reviews")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Local design sandbox requires macOS")
    engine = refinement if args.refine else agent
    budget = args.budget if args.budget is not None else engine.MAX_SPEND
    if (args.omr or args.trial or args.recipe_library) and not args.refine:
        parser.error("--omr, --trial and --recipe-library require --refine")
    if not budget.is_finite() or budget <= 0 or (not args.trial and budget > engine.MAX_SPEND):
        parser.error(f"Use a positive budget up to ${engine.MAX_SPEND}, or --refine --trial for a larger budget")
    if args.refine and budget < Decimal("0.35"):
        parser.error("Refinement requires at least $0.35")
    references, descriptions = {}, {}
    for name, source, description in args.ref:
        path = validate(f"refs/{name}.mpd")
        references[path] = placement_text(Path(source).read_text())
        descriptions[path] = description
    shelf = Shelf(args.library) if args.library else None
    if args.omr:
        from pip_agent.examples.premium_library import SetShelf

        shelf = SetShelf(None)
    studio = Studio(Library(args.ldraw), references, descriptions, shelf)
    args.out.mkdir(mode=0o700, parents=True)
    with Anthropic(max_retries=0, timeout=1200, base_url="https://api.anthropic.com") as client:
        options = {"trial": True} if args.trial else {}
        if args.recipe_library:
            options["store"] = BuilderStore(args.recipe_library)
        engine.run(client, studio, args.prompt, args.out, budget, **options)
    if not studio.published:
        sys.exit("No final model. Check events and any saved draft.")
    export(args.out, studio.lib, studio.published[0])


if __name__ == "__main__":
    main()
