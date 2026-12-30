"""Blind, local photo identification. No build brief or retrieval results enter either call."""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import time

from PIL import Image
import requests

from . import provider
from .paths import RUNS, write_json

OBSERVE = """This is a blind LEGO piece detection test. You receive only a photograph. Do not retrieve or reconstruct a known set inventory or use building instructions or tools. Work directly from visible shapes, colors, seams, proportions and attachment details. Zoom mentally and scan systematically across the entire photograph. Identify as many distinct visible LEGO part designs as you can support including small details. Avoid hidden guesses. Group repeated instances of the same design. For each, supply a precise short common name, your best single LDraw design ID if you have a visually plausible candidate (string without .dat, empty if you truly cannot name one), visible color, the region and function, and one visible cue. Include an (x,y) point ON that piece as seen in the full image, normalized 0 to 1000 for EACH axis independently with origin top left. Give confidence in the exact design match as high, medium or low. Do not use made-up numbers to fill gaps. Recognizing a shape without knowing its ID is fine. Prioritize coverage and accuracy without a quota. Return ONLY JSON {"pieces":[{"name":"short, max 34 characters","id":"","color":"plain English","region":"short section name, reuse across contiguous parts","cue":"specific location and visible clue in under 14 words","x":0,"y":0,"confidence":"low"}]}. No extra keys."""
MATCH = """Blind visual shape-matching exercise. The only reference is this single photo, plus a list of visual observations produced from this photo alone. Each point is normalized independently 0–1000 x,y. For each observation select the closest visual stand-in from your own memory of standard LDraw LEGO part IDs. The purpose is to show a possible piece next to each unidentified shape, even if only approximate. Do not consult any sources or assume a known set inventory. Prioritize the visible geometry. Pick a real, common LDraw part number even if a partial match. No tools. Return JSON only {"matches":{"3":"id_as_string",...}} using every observation number below as key, one id per value without .dat."""


def _post(key, body):
    with requests.Session() as session:
        session.trust_env = False
        return session.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + key},
            json=body,
            timeout=(10, 600),
            allow_redirects=False,
        )


def _ask(key, run, cap, image, prompt, phase, wanted):
    # Reserve for the bounded high-detail image plus a conservative byte count.
    model = provider.PHOTO_MODEL
    call, maximum = provider.reserve(
        run,
        phase,
        model,
        "medium",
        False,
        12000 + len(prompt.encode()),
        wanted,
        int(cap * provider.USD),
    )
    body = dict(
        model=model,
        store=False,
        max_output_tokens=maximum,
        reasoning={"effort": "medium"},
        text={"format": {"type": "json_object"}},
        input=[
            dict(
                role="user",
                content=[
                    dict(type="input_text", text=prompt),
                    dict(type="input_image", image_url=image, detail="high"),
                ],
            )
        ],
    )
    started = time.monotonic()
    status, usage = "unknown", None
    try:
        response = _post(key, body)
        if response.status_code != 200:
            status = str(response.status_code)
            raise provider.ProviderError("Photo analysis failed: HTTP " + status)
        data = response.json()
        usage = {k: data["usage"][k] for k in ("input_tokens", "output_tokens")}
        if data["status"] != "completed":
            raise provider.ProviderError("Incomplete photo analysis")
        text = "".join(
            part["text"]
            for item in data["output"]
            if item["type"] == "message"
            for part in item["content"]
            if part["type"] == "output_text"
        )
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Invalid photo response")
        status = "ok"
        return result
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        raise provider.ProviderError("Invalid photo response") from exc
    finally:
        provider.settle(call, status, time.monotonic() - started, usage)


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9][a-zA-Z0-9_-]{0,31}", value):
        raise ValueError("Invalid LDraw ID")
    return value.lower()


def _observations(data):
    rows = data.get("pieces")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError("Invalid photo observations")
    result = []
    for row in rows:
        if not isinstance(row, dict) or any(
            type(row.get(k)) is not int or not 0 <= row[k] <= 1000 for k in ("x", "y")
        ):
            raise ValueError("Invalid photo point")
        if row.get("confidence") not in ("low", "medium", "high"):
            raise ValueError("Invalid confidence")
        if any(
            not isinstance(row.get(k), str) or not 0 < len(row[k]) <= 256
            for k in ("name", "color", "cue", "region")
        ):
            raise ValueError("Invalid photo description")
        entry = {k: row[k] for k in ("name", "color", "region", "cue", "x", "y", "confidence")}
        entry["id"] = "" if row.get("id") == "" else _identifier(row.get("id"))
        result.append(entry)
    return result


def analyze(photo, run, cap, key):
    """Save first-pass IDs before any optional shape matches. Never merge the two."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,70}", run) or not key:
        raise ValueError("Photo analysis needs a valid run name and OpenAI key")
    path = RUNS / run / "photo-parts.json"
    if photo.stat().st_size > 20_000_000:
        raise ValueError("Photo exceeds 20 MB")
    raw = photo.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if path.exists():
        saved = json.loads(path.read_text())
        if saved["sha256"] != digest:
            raise ValueError("Photo changed. Choose a new run name")
        return saved
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > 25_000_000:
            raise ValueError("Expected a PNG, JPEG or WebP photo up to 25 megapixels")
        image = "data:" + im.get_format_mimetype() + ";base64," + base64.b64encode(raw).decode()
        im.verify()
    rows = _observations(_ask(key, run, cap, image, OBSERVE, "photo-observe", 16000))
    missing = {str(i): row for i, row in enumerate(rows, 1) if not row["id"]}
    report = dict(
        model=provider.PHOTO_MODEL,
        sha256=digest,
        pieces=rows,
        ids=sorted({row["id"] for row in rows if row["id"]}),
        stand_ins={},
        status="partial" if missing else "complete",
    )
    write_json(path, report)
    if missing:
        try:
            reply = _ask(
                key, run, cap, image, MATCH + "\n" + json.dumps(missing), "photo-match", 5000
            )
            matches = reply.get("matches")
            if isinstance(matches, dict):
                for index in missing:
                    if index in matches:
                        report["stand_ins"][index] = _identifier(matches[index])
                if len(report["stand_ins"]) == len(missing):
                    report["status"] = "complete"
        except (provider.BudgetError, provider.ProviderError, ValueError):
            pass  # The unmodified first pass is useful even without stand-ins.
        write_json(path, report)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("photo", type=Path)
    cli.add_argument("--run", required=True)
    cli.add_argument("--build", metavar="BRIEF", help="Also run a Premium workshop build")
    args = cli.parse_args()
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        cli.error("Set OPENAI_API_KEY for photo analysis")
    if args.build is not None:
        from ..worker import preflight
        from . import embeddings, pipeline
        from .designer import Options

        provider.api_key = os.getenv("ANTHROPIC_API_KEY")
        if not provider.api_key:
            cli.error("Set ANTHROPIC_API_KEY for the build")
        embeddings.api_key = key
        opts = Options(
            run=args.run,
            prompt=args.build,
            photos=(str(args.photo),),
            workshop=True,
            cache=True,
            revisions=2,
            cap=2,
            detect_photo_parts=True,
        )
        opts.check()
        preflight()
        result = pipeline.run(opts)
        print(json.dumps(result, indent=2))
        return 0 if result["finished"] else 1
    report = analyze(args.photo, args.run, 2, key)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
