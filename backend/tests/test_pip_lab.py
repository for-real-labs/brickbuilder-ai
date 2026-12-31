import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pip_lab import api
from pip_lab.worker import Trace, clean


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    monkeypatch.setenv("BRICKBUILDER_LOCAL_PROVIDERS", "true")
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app, base_url="http://localhost", client=("127.0.0.1", 1000))


def test_local_only(client, monkeypatch):
    for header in ({"host": "other.test"}, {"origin": "https://other.test"}):
        assert client.get("/pip-lab", headers=header).status_code == 403
    monkeypatch.setenv("BRICKBUILDER_LOCAL_PROVIDERS", "false")
    assert client.get("/pip-lab").status_code == 404


def test_config_and_missing_key(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert client.put("/pip-lab", json={"design": "Use white."}).status_code == 200
    assert client.get("/pip-lab").json()["config"]["design"] == "Use white."
    for invalid in [{"model": "other"}, {"parts": 0}, {"budget": 3}, {"path": "../.env"}]:
        assert client.put("/pip-lab", json=invalid).status_code == 422
    assert client.post("/pip-lab/runs", json={}).status_code == 409
    assert not client.get("/pip-lab").json()["runs"]


def test_snapshot_trace_and_artifact_boundaries(client, tmp_path):
    run = tmp_path / str(uuid.uuid4())
    api.save(run / "config.json", dict(sample=True, created="today", config=api.Harness().model_dump()))
    trace = Trace(run, dict(design="Use curves.", review="Check the outline."))
    with trace.scope("design", "Draft", "designer.py"):
        assert trace.prompt("design", "Base", [{"type": "image", "source": "private"}]) == "Base\n\nUse curves."
        trace.audit("open", (str(api.BACKEND / ".env"), "r", 0))
        trace.audit("open", (str(api.BACKEND / "pip_agent/prompts.py"), "r", 0))
    with trace.scope("review", "Inspect", "review.py"):
        assert trace.prompt("review", "Base", []) == "Base\n\nCheck the outline."
    trace.stream.write('{"partial":')
    trace.stream.close()
    api.save(run / "result.json", {"status": "published"})
    client.put("/pip-lab", json={"prompt": "Changed"})
    path = "/pip-lab/runs/" + run.name
    response = client.get(path)
    assert response.json()["config"]["prompt"] != "Changed"
    assert "private" not in response.text and ".env" not in response.text
    assert "pip_agent/prompts.py" in response.text
    assert response.json()["events"][-1]["stage"] == "review"
    assert client.get(path + "/config.json").status_code == 422
    assert client.get(path + "/model.ldr").status_code == 404
    (run / "model.ldr").write_text("0 test")
    assert client.get(path + "/model.ldr").text == "0 test"
    assert clean({"signature": "secret", "openai_item": {}, "summary": "ok"}) == {"summary": "ok"}


def test_sample_build(tmp_path):
    library = Path(os.getenv("LDRAW_DIR", "~/ldraw")).expanduser()
    if not (library / "LDConfig.ldr").exists():
        pytest.skip("No local LDraw library")
    config = api.Harness(design="Keep the stripes.", review="Check the lantern.")
    api.save(tmp_path / "config.json", dict(sample=True, config=config.model_dump()))
    subprocess.run([sys.executable, "-m", "pip_lab.worker", str(tmp_path)], cwd=api.BACKEND,
                   check=True, timeout=180, env={**os.environ, "LDRAW_DIR": str(library)})
    result = api.read(tmp_path / "result.json")
    assert result["status"] == "published"
    assert float(result["cost"]) == 0
    assert {"model.ldr", "preview.png", "build.py"} <= set(result["artifacts"])
    events = [json.loads(line) for line in (tmp_path / "trace.jsonl").read_text().splitlines()]
    assert {e["stage"] for e in events} == {"setup", "search", "design", "build", "checks", "render", "review", "finish"}
    prompts = {e["stage"]: e["data"]["system"] for e in events if e["name"] == "Prompt"}
    assert prompts["design"].endswith(config.design)
    assert prompts["review"].endswith(config.review)


def test_engineer_requires_photo_and_excludes_it_from_settings(client,monkeypatch,tmp_path):
    import base64
    import io
    from PIL import Image
    monkeypatch.setenv("ANTHROPIC_API_KEY","example")
    config={"model":"pip-engineer","rounds":12,"budget":.99}
    assert client.post("/pip-lab/runs",json=config).status_code==422
    assert client.post("/pip-lab/runs",json={**config,"photo":"L2V0Yw=="}).status_code==422
    assert client.put("/pip-lab",json={**config,"budget":2}).status_code==422
    raw=io.BytesIO()
    Image.new("RGB",(4,4),"white").save(raw,"PNG")
    data=base64.b64encode(raw.getvalue()).decode()
    class Stopped:
        def wait(self):
            return 0
    monkeypatch.setattr(api.subprocess,"Popen",lambda *a,**kw:Stopped())
    assert client.post("/pip-lab/runs",json={**config,"photo":data,"inventory":"0 MODEL"}).status_code==422
    stock="part,color,quantity\n3023,4,1"
    response=client.post("/pip-lab/runs",json={**config,"photo":data,"inventory":stock})
    assert response.status_code==200
    path=tmp_path/response.json()["id"]
    assert (path/"input/reference.png").is_file()
    assert data not in (path/"config.json").read_text()
    assert "photo" not in api.read(tmp_path/"harness.json")
    assert "inventory" not in api.read(tmp_path/"harness.json")
    assert (path/"input/inventory.csv").read_text()==stock


def test_engineer_lab_worker_no_paid_calls(tmp_path):
    library=Path(os.getenv("LDRAW_DIR","~/ldraw")).expanduser()
    if not (library/"LDConfig.ldr").exists():
        pytest.skip("needs official part meshes")
    from PIL import Image
    (tmp_path/"input").mkdir()
    Image.new("RGB",(10,10),"white").save(tmp_path/"input/reference.png")
    (tmp_path/"input/inventory.csv").write_text("part,color,quantity\n3023,4,2")
    config=api.Harness(model="pip-engineer",rounds=1,budget=.99)
    api.save(tmp_path/"config.json",{"sample":False,"config":config.model_dump()})
    code="""
import os
from pathlib import Path
from pip_lab.worker import main
from pip_premium_chatgpt.engine import provider
def reply(run,phase,*args,**kwargs):
    if phase in ("study","design"):
        assert "3023 4x2" in str(args)
    return {'study':'#3023','design':"put('3023',4,0,0,0)","compare":"1\\nNEAR"}[phase],"ok"
provider.complete=reply
main(Path(os.environ["PIP_STUDWORK_JOB"]))
"""
    subprocess.run([sys.executable,"-c",code],cwd=api.BACKEND,check=True,timeout=90,
        env={**os.environ,"ANTHROPIC_API_KEY":"test","PIP_STUDWORK_JOB":str(tmp_path),"LDRAW_DIR":str(library)})
    result=api.read(tmp_path/"result.json")
    assert result["status"]=="validated",result
    assert {"model.ldr","preview.png","build.py","parts.json"}<=set(result["artifacts"])
    assert "reference.png" not in result["artifacts"]
    usage=api.read(tmp_path/"runs/engineer/report.json")["inventory_usage"]
    assert usage["matched"]==1 and usage["unused"]==[["3023",4,1]]


def test_engineer_default_budget():
    from pip_lab.api import Harness
    assert Harness(model="pip-engineer").budget == 1.90
