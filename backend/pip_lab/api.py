"""Mounted only by local_run.py. Run snapshots and artifacts stay in this checkout."""
import json
import os
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from pip_engineer import MAX_USD
from src.utils.building_agents import PIP_MODELS, key_env_for
from src.utils.local_provider_connections import require_local_development

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND / ".pip-lab"
LOCK = threading.Lock()
ACTIVE = {}
router = APIRouter(prefix="/pip-lab", dependencies=[Depends(require_local_development)])


class Harness(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    inventory: str | None = Field(default=None, exclude=True, repr=False, max_length=65536)
    photo: str | None = Field(default=None, exclude=True, repr=False)
    prompt: str = Field(default="A red lighthouse on a rocky island", min_length=1, max_length=4000)
    model: str = PIP_MODELS[0]
    budget: float = Field(default=0.40, ge=0.01, le=2)
    rounds: int = Field(default=6, ge=1, le=20)
    parts: int = Field(default=500, ge=1, le=5000)
    effort: Literal["low", "medium", "high"] = "medium"
    examples: bool = True
    search: str = Field(default="", max_length=2000)
    design: str = Field(default="", max_length=4000)
    review: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def limits(self):
        if self.model == "pip-engineer":
            if "budget" not in self.model_fields_set:
                self.budget = MAX_USD
            if self.budget > MAX_USD:
                raise ValueError("Pip Engineer has a $1.90 maximum.")
            if self.inventory is not None:
                from pip_engineer.inventory import parse
                parse(self.inventory)
        elif self.inventory is not None:
            raise ValueError("Parts CSV is only supported in Pip Engineer.")
        elif self.rounds > 6 or self.photo is not None:
            raise ValueError("Use up to six rounds and no photo for this model.")
        return self

    @field_validator("model")
    @classmethod
    def supported(cls, value):
        if value not in (*PIP_MODELS, "premium", "pip-engineer"):
            raise ValueError("Unknown Pip model")
        return value


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value), encoding="utf-8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def directory(run_id: uuid.UUID):
    path = ROOT / str(run_id)
    if not (path / "config.json").is_file():
        raise HTTPException(404, "Unknown run")
    return path


def status(path):
    if (path / "result.json").exists():
        return read(path / "result.json")
    if path.name in ACTIVE:
        return {"status": "running"}
    return {"status": "interrupted"}


@router.get("")
def index():
    config = ROOT / "harness.json"
    runs = []
    for path in ROOT.glob("*/config.json"):
        record = read(path)
        runs.append(dict(id=path.parent.name, created=record["created"], sample=record["sample"],
                         prompt=record["config"]["prompt"], status=status(path.parent)["status"]))
    return dict(config=read(config) if config.exists() else Harness().model_dump(),
                models=PIP_MODELS, runs=sorted(runs, key=lambda run: run["created"], reverse=True))


def require_json(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Use JSON")


@router.put("", dependencies=[Depends(require_json)])
def update(config: Harness):
    with LOCK:
        save(ROOT / "harness.json", config.model_dump())
    return config


def reap(process, path):
    process.wait()
    with LOCK:
        ACTIVE.pop(path.name, None)


@router.post("/runs", dependencies=[Depends(require_json)])
def launch(config: Harness, sample: bool = False):
    reference = None
    key = key_env_for(config.model) if config.model != "pip-engineer" else "ANTHROPIC_API_KEY"
    if not sample and config.model == "pip-engineer":
        from .engineer import photo_png
        try:
            reference = photo_png(config.photo)
        except ValueError:
            raise HTTPException(422, "Choose a valid PNG, JPEG or WebP up to 8 MB and 24 megapixels.") from None
    if not sample and not os.getenv(key):
        raise HTTPException(409, f"Set {key} in Generation settings on the home page first.")
    with LOCK:
        if ACTIVE:
            raise HTTPException(409, "A Pip lab run is already in progress.")
        path = ROOT / str(uuid.uuid4())
        record = dict(created=datetime.now(timezone.utc).isoformat(), sample=sample, config=config.model_dump())
        save(ROOT / "harness.json", record["config"])
        save(path / "config.json", record)
        if reference is not None:
            (path / "input").mkdir(mode=0o700)
            (path / "input/reference.png").write_bytes(reference)
            if config.inventory:
                (path / "input/inventory.csv").write_text(config.inventory, encoding="utf-8")
        process = subprocess.Popen([sys.executable, "-m", "pip_lab.worker", str(path)], cwd=BACKEND)
        ACTIVE[path.name] = process
        threading.Thread(target=reap, args=(process, path), daemon=True).start()
    return {"id": path.name}


@router.get("/runs/{run_id}")
def inspect(run_id: uuid.UUID):
    path = directory(run_id)
    result = status(path)
    events = []
    trace = path / "trace.jsonl"
    if trace.exists():
        with trace.open(encoding="utf-8") as stream:
            for line in stream:
                if line.endswith("\n"):
                    events.append(json.loads(line))
    return dict(**read(path / "config.json"), **result, events=events)


@router.get("/runs/{run_id}/{artifact}")
def download(run_id: uuid.UUID, artifact: Literal["preview.png", "model.ldr", "build.py", "design.lua", "bom.csv", "parts.csv", "parts.json"]):
    path = directory(run_id) / artifact
    if not path.is_file():
        raise HTTPException(404, "Artifact unavailable")
    return FileResponse(path, media_type="image/png" if artifact == "preview.png" else "application/octet-stream")


@router.get("/runs/{run_id}/views/{number}")
def view(run_id: uuid.UUID, number: int):
    path = directory(run_id) / "views" / f"{number}.png"
    if not path.is_file():
        raise HTTPException(404, "View unavailable")
    return FileResponse(path, media_type="image/png")
