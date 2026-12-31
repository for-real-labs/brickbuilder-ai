"""Local photo handling and tracing for Pip Engineer."""

import base64
import io
import os
import shutil

from PIL import Image, ImageOps


def photo_png(encoded):
    """Accept image bytes only. Strip metadata and use a bounded raster in the worker."""
    if not encoded or len(encoded) > 12_000_000:
        raise ValueError("Select a PNG, JPEG or WebP up to 8 MB.")
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Photo too large.")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as photo:
            if photo.width * photo.height > 24_000_000:
                raise ValueError("Use an image under 24 megapixels.")
            image = ImageOps.exif_transpose(photo).convert("RGBA")
            image.thumbnail((2400, 2400))
            image.info.clear()
            result = io.BytesIO()
            image.save(result, format="PNG")
            return result.getvalue()
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("Invalid reference image.") from exc


def engineer(trace):
    os.environ["PIP_STUDWORK_JOB"] = str(trace.root)
    from pip_agent.ldraw import default_library_dir

    os.environ["LDRAW_DIR"] = str(default_library_dir())
    from pip_agent.runner import SubprocessScriptRunner
    from pip_engineer.__main__ import generate
    from pip_engineer.workshop import Workshop
    from pip_premium_chatgpt.engine import provider

    provider.api_key = os.environ["ANTHROPIC_API_KEY"]
    complete = provider.complete

    def traced(run, phase, system, messages, **kwargs):
        stage = {"study": "search", "design": "design"}.get(phase, "review")
        with trace.scope(stage, phase, "pip_engineer/vision.py"):
            system = trace.prompt(stage, system, messages, **kwargs)
            reply = complete(run, phase, system, messages, **kwargs)
            trace.log("Response", reply[0])
            return reply

    provider.complete = traced
    trace.observe(
        SubprocessScriptRunner,
        "run",
        "build",
        lambda result: result.error or "Script completed",
    )

    def review_views(result, worker, code, folder):
        with trace.scope("render", "Revision views", folder.name):
            trace.capture_views(sorted(folder.glob("*.png")))
        return []

    trace.observe(
        Workshop,
        "review",
        "checks",
        lambda result: result.feedback,
        views=review_views,
    )
    trace.capture_views([trace.root / "input/reference.png"])
    trace.log("Run label", trace.config["prompt"])
    stock = trace.root / "input/inventory.csv"
    result = generate(
        [trace.root / "input/reference.png"],
        trace.config["budget"],
        trace.config["rounds"],
        parts_csv=stock if stock.exists() else None,
    )
    trace.log("Outcome", result, "finish")
    if result["accepted"] is not None:
        selected = trace.root / "runs/engineer" / f"v{result['accepted']}"
        if result.get("detail_folder"):
            selected = selected / result["detail_folder"]
        elif result.get("surface_folder"):
            selected = selected / result["surface_folder"]
        elif result.get("pose_selected"):
            selected = selected / result["pose_folder"]
        script = selected / (
            "seated.py" if (selected / "seated.py").exists() else "build.py"
        )
        shutil.copyfile(script, trace.root / "build.py")
        for name in ["model.ldr", "parts.json"]:
            shutil.copyfile(selected / name, trace.root / name)
        shutil.copyfile(selected / "front.png", trace.root / "preview.png")
    return {
        "status": "validated" if result["accepted"] is not None else "failed",
        "cost": result["cost_usd"],
        "inventory": {k: result["inventory_usage"][k] for k in ("used_ids", "listed_ids", "placed")}
        if result.get("inventory_usage") else None,
        "reason": result.get("layout_review", {}).get("pose_comparison")
        or result.get("detail_review", {}).get("pose_comparison")
        or result.get("surface_review", {}).get("pose_comparison")
        or result.get("pose_comparison")
        or result.get("comparison")
        or result.get("stopped")
        or "No verified design.",
    }
