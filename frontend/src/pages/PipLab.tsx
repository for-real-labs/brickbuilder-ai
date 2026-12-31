import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  Play,
  FlaskConical,
  Check,
  FileCode2,
  Download,
} from "lucide-react";
import posthog from "posthog-js";
import "./PipLab.css";

const base =
  (import.meta.env.VITE_LOCAL_API_URL || "http://127.0.0.1:8002") + "/pip-lab";
const stages = [
  [
    "setup",
    "Brief & setup",
    "Load the parts catalog and assemble the base instructions.",
    "app.py · prompts.py",
    "designer.py · prompts/",
  ],
  [
    "search",
    "Find references",
    "Look for examples, techniques and starting geometry.",
    "examples/retrieval.py · recipes/",
    "targets.py · retrieval.py",
  ],
  [
    "design",
    "Design",
    "Send instructions, current build state and tools to the model.",
    "lean.py · prompts.py",
    "designer.py · invention.py · provider.py",
  ],
  [
    "build",
    "Build",
    "Execute the construction script in the sandbox.",
    "runner.py · sandbox.py · kit.py",
    "repair.py · sandbox.py",
  ],
  [
    "checks",
    "Check & repair",
    "Inspect connections, collisions and automatic repairs.",
    "checks.py · repair.py",
    "review.py · physical.py",
  ],
  [
    "render",
    "Render",
    "Turn the current geometry into views for inspection.",
    "software_render.py",
    "render.py",
  ],
  [
    "review",
    "Review & revise",
    "Inspect the result and decide whether to revise. This step depends on the build.",
    "lean.py · recovery.py",
    "review.py · refinement.py",
  ],
  [
    "finish",
    "Select & export",
    "See which build was kept and why the run ended.",
    "agent.py · tools.py",
    "pipeline.py · export.py",
  ],
] as const;
type Stage = typeof stages[number][0];
type Config = {
  prompt: string;
  model: string;
  budget: number;
  rounds: number;
  parts: number;
  effort: string;
  examples: boolean;
  search: string;
  design: string;
  review: string;
};
type Entry = { stage: Stage; name: string; seconds: number; data: unknown };
type Summary = {
  id: string;
  created: string;
  sample: boolean;
  prompt: string;
  status: string;
};
type Index = { models: string[]; config: Config; runs: Summary[] };
type Run = {
  config: Config;
  sample: boolean;
  status: string;
  reason?: string;
  inventory?: { listed_ids: number; used_ids: number; placed: number };
  cost?: string;
  events: Entry[];
  artifacts?: string[];
};
const track = (action: string, stage?: Stage) =>
  posthog.capture("pip_lab_" + action, { stage });
async function api<T>(
  path = "",
  method = "GET",
  config?: Config & { photo?: string; inventory?: string }
): Promise<T> {
  const response = await fetch(base + path, {
    method,
    cache: "no-store",
    ...(config
      ? {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(config),
        }
      : {}),
  });
  const body = await response.json();
  if (!response.ok)
    throw Error(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.[0]?.msg || "Check the harness settings."
    );
  return body;
}
function eventTitle(e: Entry) {
  if (e.name === "View") return (e.data as { file: string }).file;
  const tool = (e.data as { name?: string })?.name;
  return e.name.replaceAll("_", " ") + (tool ? " · " + tool : "");
}
function display(data: unknown): string {
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(display).join("\n\n");
  if (!data || typeof data !== "object") return String(data);
  return Object.entries(data)
    .map(([key, value]) => key.replaceAll("_", " ") + " · " + display(value))
    .join("\n");
}

function Evidence({
  events,
  stage,
  url,
}: {
  events: Entry[];
  stage: Stage;
  url: string;
}) {
  const [filter, setFilter] = useState("");
  const files = events.filter((e) => e.name === "File read");
  const actions = events.filter((e) => e.name !== "File read");
  return (
    <>
      <h3>Run trace</h3>
      {!actions.length && <p>No events recorded for this stage.</p>}
      {actions.map((e, i) => (
        <details
          id={"trace-" + i}
          key={i}
          onToggle={(ev) => {
            if (ev.currentTarget.open) track("event_opened", stage);
          }}
        >
          <summary>
            <span>{eventTitle(e)}</span>
            <small>+{e.seconds}s</small>
          </summary>
          {e.name === "View" ? (
            <img
              loading="lazy"
              alt={(e.data as { file: string }).file}
              src={url + "views/" + (e.data as { number: number }).number}
            />
          ) : (
            <pre>{display(e.data)}</pre>
          )}
        </details>
      ))}
      {actions.some((e) => e.name === "Prompt") &&
        !actions.some((e) => e.name === "Reasoning summary" && e.data) && (
          <p>No reasoning summary returned for this stage.</p>
        )}
      <details>
        <summary>
          <span>File reads</span>
          <small>{files.length}</small>
        </summary>
        <p>
          First read attempts observed by the worker in this stage. Sandbox
          subprocesses and native code are outside this list.
        </p>
        {!!files.length && (
          <input
            placeholder="Filter paths"
            aria-label="Filter paths"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        )}
        <pre>
          {files
            .map((e) => String(e.data))
            .filter((path) => path.toLowerCase().includes(filter.toLowerCase()))
            .join("\n") || "No matching reads."}
        </pre>
      </details>
    </>
  );
}
export default function PipLab() {
  const [index, setIndex] = useState<Index>();
  const [config, setConfig] = useState<Config>();
  const photoVersion = React.useRef(0);
  const [inventory, setInventory] = useState<File>();
  const [photo, setPhoto] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [id, setId] = useState("");
  const [run, setRun] = useState<Run>();
  const [stage, select] = useState<Stage>("setup");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    api<Index>()
      .then((data) => {
        if (active) {
          setIndex(data);
          setConfig(data.config);
          setId(data.runs[0]?.id || "");
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  useEffect(() => {
    if (!id) return;
    let active = true,
      timer: number;
    async function poll() {
      try {
        const data = await api<Run>("/runs/" + id);
        if (!active) return;
        setRun(data);
        if (data.status === "running") timer = window.setTimeout(poll, 1500);
        else {
          const updated = await api<Index>();
          if (active) setIndex(updated);
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id, attempt]);
  if (!config || !index)
    return (
      <div className="lab">
        {error ? (
          <button
            onClick={() => {
              setError("");
              retry(attempt + 1);
            }}
          >
            Retry local connection · {error}
          </button>
        ) : (
          "Opening Pip lab…"
        )}
      </div>
    );
  const c = config;
  const engineer = c.model === "pip-engineer";
  const premium = c.model === "premium";
  const info = stages.find((s) => s[0] === stage)!;
  const events = run?.events.filter((e) => e.stage === stage) || [];
  const url = base + "/runs/" + id + "/";
  const running = run?.status === "running";
  const timeline = run?.events.filter((e) => e.name !== "File read") || [];
  const change = (patch: Partial<Config>) => {
    setDirty(true);
    setConfig({ ...c, ...patch });
    setError("");
  };
  function open(value: string) {
    setRun(undefined);
    setId(value);
    setError("");
  }
  async function submit(action: "save" | "generate" | "sample") {
    setBusy(true);
    setError("");
    track(action);
    try {
      if (action === "save") setConfig(await api<Config>("", "PUT", c));
      else {
        const result = await api<{ id: string }>(
          "/runs?sample=" + (action === "sample"),
          "POST",
          engineer && action === "generate"
            ? {
                ...c,
                photo: photo.split(",")[1],
                inventory: await inventory?.text(),
              }
            : c
        );
        open(result.id);
        setIndex(await api<Index>());
      }
      setDirty(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function number(
    key: "budget" | "rounds" | "parts",
    label: string,
    min: number,
    max: number,
    step = 1
  ) {
    return (
      <label>
        {label}
        <input
          type="number"
          value={c[key] || ""}
          min={min}
          max={max}
          step={step}
          onChange={(e) => change({ [key]: Number(e.target.value) })}
        />
      </label>
    );
  }
  return (
    <main className="lab ph-no-capture">
      <header>
        <a href="/" aria-label="Back to BrickBuilder">
          <ArrowLeft size={18} />
        </a>
        <img src="/pets/pip.webp" alt="" />
        <h1>Pip lab</h1>
        <small>LOCAL</small>
        <div className="lab-controls">
          <button disabled={busy} onClick={() => submit("save")}>
            {dirty ? (
              "Save harness"
            ) : (
              <>
                <Check size={15} /> Saved
              </>
            )}
          </button>
          <button
            className="primary"
            disabled={busy || running || (engineer && !photo)}
            onClick={() => submit("generate")}
          >
            <Play size={15} />
            {running ? "Running…" : "Save & generate"}
          </button>
        </div>
      </header>
      {error && <div role="alert">{error}</div>}
      <div className="lab-grid">
        <aside>
          <h3>Generation flow</h3>
          <nav>
            {stages.map(([key, label], i) => {
              const count = run?.events.filter(
                (e) => e.stage === key && e.name !== "File read"
              ).length;
              return (
                <button
                  key={key}
                  aria-current={stage === key ? "step" : undefined}
                  onClick={() => {
                    select(key);
                    track("stage_selected", key);
                  }}
                >
                  <b>{i + 1}</b>
                  {engineer && key === "search" ? "Study photo" : label}
                  {!!count && <small>{count}</small>}
                </button>
              );
            })}
          </nav>
          <p>
            Builds can loop through checks and revisions. Counts show recorded
            events.
          </p>
          <button disabled={busy || running} onClick={() => submit("sample")}>
            <FlaskConical size={16} />
            Run offline sample
          </button>
          <p>
            Fixed lighthouse script. Uses real checks and rendering, with no API
            calls.
          </p>
        </aside>
        <section key={stage}>
          <h2>{engineer && stage === "search" ? "Study photo" : info[1]}</h2>
          <p>
            {engineer && stage === "search"
              ? "Estimate parts, proportions and connections from your image."
              : info[2]}
          </p>
          <div className="lab-source">
            <FileCode2 size={15} />{" "}
            {engineer
              ? "pip_engineer/" +
                {
                  setup: "__main__",
                  search: "vision",
                  design: "design",
                  build: "frames",
                  checks: "surfaces",
                  render: "workshop",
                  review: "revision",
                  finish: "__main__",
                }[stage] +
                ".py"
              : (premium ? "pip_premium_chatgpt/engine/" : "pip_agent/") +
                info[premium ? 4 : 3]}
          </div>
          {stage === "setup" && (
            <>
              <label>
                {engineer ? "Run label" : "Build brief"}
                {engineer ? (
                  <input
                    value={c.prompt}
                    onChange={(e) => change({ prompt: e.target.value })}
                  />
                ) : (
                  <textarea
                    value={c.prompt}
                    onChange={(e) => change({ prompt: e.target.value })}
                  />
                )}
              </label>
              <label>
                Engine & model
                <select
                  value={c.model}
                  onChange={(e) => {
                    const model = e.target.value;
                    photoVersion.current++;
                    setInventory(undefined);
                    setPhoto("");
                    track("engine_selected", "setup");
                    if (model === "pip-engineer") {
                      change({
                        model,
                        budget: 1.9,
                        rounds: 12,
                        prompt: "Photo study",
                      });
                    } else change({ model, rounds: Math.min(6, c.rounds) });
                  }}
                >
                  {index.models.map((m) => (
                    <option key={m} value={m}>
                      Standard · {m}
                    </option>
                  ))}
                  <option value="premium">Premium · Opus</option>
                  <option value="pip-engineer">
                    Engineer · Claude Sonnet 5.6
                  </option>
                </select>
              </label>
              {engineer && (
                <>
                  <label>
                    Reference photo
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      onChange={(e) => {
                        const version = ++photoVersion.current;
                        const file = e.target.files?.[0];
                        setPhoto("");
                        if (!file) return;
                        if (file.size > 8 * 1024 * 1024) {
                          setError("Choose a photo up to 8 MB.");
                          return;
                        }
                        const reader = new FileReader();
                        reader.onload = () => {
                          if (version !== photoVersion.current) return;
                          setPhoto(String(reader.result));
                          setError("");
                          track("photo_selected", "setup");
                        };
                        reader.onerror = () =>
                          setError("Could not read photo.");
                        reader.readAsDataURL(file);
                      }}
                    />
                  </label>
                  <label>
                    Parts list (optional)
                    <input
                      type="file"
                      accept=".csv,text/csv"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file && file.size > 65536) {
                          e.target.value = "";
                          setInventory(undefined);
                          setError("Choose a parts CSV up to 64 KiB.");
                          return;
                        }
                        setInventory(file);
                        setError("");
                      }}
                    />
                  </label>
                  <p>
                    Use LDraw IDs and the CSV header{" "}
                    <code>part,color,quantity</code>. Pip can only use listed
                    IDs. Colors and quantities can vary. Generation sends the
                    photo (PNG, JPEG or WebP up to 8 MB) and any parts list to
                    Anthropic and saves both with this local run.
                  </p>
                  <p>
                    Pip aims for $1 when possible. Repairs and visual review can
                    use the remaining budget.
                  </p>
                  {photo && (
                    <img
                      className="lab-reference"
                      alt="Selected reference"
                      src={photo}
                    />
                  )}
                </>
              )}
              <div className="lab-fields">
                {number(
                  "budget",
                  engineer ? "Maximum AI cost ($)" : "AI budget ($)",
                  0.01,
                  engineer ? 1.9 : 2,
                  0.01
                )}
                {number(
                  "rounds",
                  engineer
                    ? "Revisions (1–20)"
                    : premium
                    ? "Drafts (1–6)"
                    : "Rounds (1–6)",
                  1,
                  engineer ? 20 : 6
                )}
                {!premium &&
                  !engineer &&
                  number("parts", "Part limit", 1, 5000)}
                {!engineer && (
                  <label>
                    Effort
                    <select
                      value={c.effort}
                      onChange={(e) => change({ effort: e.target.value })}
                    >
                      {["low", "medium", "high"].map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              <p>
                Generation uses your local provider keys and may incur charges.
                Changes apply only to lab runs.
              </p>
            </>
          )}
          {stage === "search" && !engineer && (
            <>
              <label>
                <input
                  type="checkbox"
                  checked={c.examples}
                  onChange={(e) => change({ examples: e.target.checked })}
                />{" "}
                {premium ? "Search for reference images" : "Use example builds"}
              </label>
              {!premium && (
                <label>
                  Search query override
                  <textarea
                    placeholder="Leave blank to use the brief"
                    value={c.search}
                    onChange={(e) => change({ search: e.target.value })}
                  />
                </label>
              )}
            </>
          )}
          {(stage === "design" || stage === "review") && (
            <label>
              Append to {stage} system prompts
              <textarea
                placeholder="Additional instructions for this stage…"
                value={c[stage]}
                onChange={(e) => change({ [stage]: e.target.value })}
              />
            </label>
          )}
          {run && (
            <>
              <p className="lab-note">
                Trace from{" "}
                {run.sample ? "the offline sample" : run.config.model} ·{" "}
                {run.sample ? "A striped lighthouse" : run.config.prompt}
              </p>
              <Evidence key={id} events={events} stage={stage} url={url} />
            </>
          )}
        </section>
        <aside>
          <h3>Run history</h3>
          <select
            aria-label="Run history"
            value={id}
            onChange={(e) => {
              open(e.target.value);
              track("history_selected");
            }}
          >
            <option value="">Harness only</option>
            {index.runs.map((r) => (
              <option key={r.id} value={r.id}>
                {new Date(r.created).toLocaleString()} ·{" "}
                {r.sample ? "Sample" : r.prompt.slice(0, 50)}
              </option>
            ))}
          </select>
          {run ? (
            <>
              <h2>{run.status}</h2>
              <p aria-live="polite">
                {run.sample ? "Offline sample" : run.config.model}{" "}
                {run.cost != null && " · $" + Number(run.cost).toFixed(3)}{" "}
                {run.reason && " · " + run.reason}
              </p>
              {run.inventory && (
                <p>
                  All {run.inventory.placed} pieces use listed IDs. Pip used{" "}
                  {run.inventory.used_ids} of {run.inventory.listed_ids}{" "}
                  distinct part IDs.
                </p>
              )}
              {run.artifacts?.includes("preview.png") && (
                <img
                  className="lab-preview"
                  alt="Pip build preview"
                  src={url + "preview.png"}
                />
              )}
              {run.artifacts
                ?.filter((a) => a !== "preview.png")
                .map((a) => (
                  <a
                    className="lab-file"
                    key={a}
                    href={url + a}
                    download={a}
                    onClick={() => track("download")}
                  >
                    <Download size={14} />
                    {a}
                  </a>
                ))}
              <details>
                <summary>Run settings</summary>
                <pre>{JSON.stringify(run.config, null, 2)}</pre>
              </details>
              <button
                onClick={() => {
                  photoVersion.current++;
                  setInventory(undefined);
                  setPhoto("");
                  change(run.config);
                  track("restore");
                }}
              >
                Load settings into harness
              </button>
              <h3>Timeline</h3>
              {timeline.map((e, i) => (
                <button
                  className="lab-step"
                  key={i}
                  onClick={() => {
                    select(e.stage);
                    const position = timeline
                      .slice(0, i)
                      .filter((x) => x.stage === e.stage).length;
                    requestAnimationFrame(() => {
                      const target = document.getElementById(
                        "trace-" + position
                      ) as HTMLDetailsElement | null;
                      if (target) {
                        target.open = true;
                        target.scrollIntoView({ block: "center" });
                      }
                    });
                    track("timeline_selected", e.stage);
                  }}
                >
                  <small>{e.seconds}s</small>
                  {eventTitle(e)}
                </button>
              ))}
            </>
          ) : (
            <div className="lab-empty">
              <FlaskConical size={32} />
              <h2>No run selected</h2>
              <p>
                Run the sample or generate a build to see its preview, decisions
                and files here.
              </p>
            </div>
          )}
        </aside>
      </div>
    </main>
  );
}
