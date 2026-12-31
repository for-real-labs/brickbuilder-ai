import React, { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import posthog from "posthog-js";
import { LdrToMpdApiService } from "../services/ldrToMpdApi";
import { useAuth } from "../contexts/AuthContext";
import { ThreeLDRViewer } from "../components/ThreeLDRViewer";
import { authenticatedApiFetch } from "../services/apiFetch";
import { BUILDER_API_BASE_URL } from "../services/pipAgentApi";

const states = {
  pending: "Pending",
  approved: "Approved",
  needs_work: "Needs work",
  rejected: "Rejected",
  disabled: "Disabled",
};
type Status = keyof typeof states;
const actions: Record<Status, Status[]> = {
  pending: ["approved", "needs_work", "rejected"],
  approved: ["disabled"],
  disabled: ["approved", "needs_work", "rejected"],
  needs_work: ["approved", "rejected"],
  rejected: ["needs_work"],
};
type Summary = {
  id: string;
  title: string;
  status: Status;
  note: string;
  revision: number;
  fingerprint: string;
};
type Detail = Summary & {
  indices: number[];
  source?: string[];
  recipe: { drawing: string[]; alternate?: string[]; angles?: number[] };
};
type Queue = { items: Summary[]; total: number };
const endpoint = BUILDER_API_BASE_URL + "/admin/assembly-reviews";
const button =
  "rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold hover:border-blue-500 disabled:opacity-50";
const track = (action: string) =>
  posthog.capture("assembly_review_clicked", { action });

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await authenticatedApiFetch(endpoint + path, init);
  if (!response.ok)
    throw new Error(
      response.status === 409
        ? "This review changed. Reload before deciding."
        : "Could not open or update this review. Check your session and reload."
    );
  return response.json();
}

export default function AssemblyReviews() {
  const { session, loading } = useAuth();
  if (loading) return null;
  if (!session) return <Navigate replace to="/login" />;
  if (session.user?.email?.toLowerCase() !== "jakejohnson3700@gmail.com")
    return <Navigate replace to="/" />;
  return <ReviewQueue />;
}

function ReviewQueue() {
  const [params, setParams] = useSearchParams();
  const id = params.get("candidate");
  const [status, setStatus] = useState<Status>("pending");
  const [offset, setOffset] = useState(0);
  const [queue, setQueue] = useState<Queue>();
  const [detail, setDetail] = useState<Detail>();
  const [version, reload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [note, setNote] = useState("");
  const [view, setView] = useState("Assembly");
  useEffect(() => {
    let active = true;
    setQueue(undefined);
    request<Queue>("?status=" + status + "&offset=" + offset)
      .then((q) => {
        if (active) setQueue(q);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [status, offset, version]);
  const selected = id || queue?.items[0]?.id;
  useEffect(() => {
    let active = true;
    setDetail(undefined);
    setView("Assembly");
    if (selected)
      request<Detail>("/" + encodeURIComponent(selected))
        .then((row) => {
          if (active) {
            setDetail(row);
            setNote(row.note);
          }
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [selected, version]);
  function filter(value: Status, page = 0) {
    setError("");
    setNotice("");
    setStatus(value);
    setOffset(page);
    setParams({});
    track("filter_" + value);
  }
  async function decide(next: Status) {
    if (!detail || busy) return;
    setBusy(true);
    setError("");
    track(next);
    try {
      const { fingerprint, revision } = detail;
      await request("/" + detail.id, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fingerprint, revision, status: next, note }),
      });
      setNotice(states[next] + " · " + detail.title);
      setDetail(undefined);
      setQueue(undefined);
      setParams({});
      setOffset(0);
      reload((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="ph-no-capture min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto max-w-6xl px-4 py-6 sm:p-8">
        <Link
          className="text-sm font-semibold text-blue-700"
          onClick={() => track("dashboard")}
          to="/dashboard"
        >
          ← Dashboard
        </Link>
        <h1 className="mt-4 text-3xl font-bold tracking-tight">
          Assembly reviews
        </h1>
        <p className="mt-2 text-slate-600">
          Only approved assemblies are available to Pip in new builds.
        </p>
        {error && (
          <p role="alert" className="mt-3 text-red-700">
            {error}{" "}
            <button
              className={button}
              onClick={() => {
                track("reload");
                setError("");
                reload((v) => v + 1);
              }}
            >
              Reload
            </button>
          </p>
        )}
        {notice && (
          <p role="status" className="mt-3 text-green-800">
            {notice}
          </p>
        )}
        <div className="mt-6 grid gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <aside className="min-w-0">
            <select
              className="w-full rounded-xl border border-slate-300 bg-white p-3 font-semibold"
              aria-label="Review status"
              value={status}
              disabled={busy}
              onChange={(e) => filter(e.target.value as Status)}
            >
              {Object.entries(states).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                  {key === status && queue ? " (" + queue.total + ")" : ""}
                </option>
              ))}
            </select>
            <div className="mt-3 max-h-36 overflow-auto lg:max-h-[65vh]">
              {queue?.items.map((item) => (
                <button
                  key={item.id}
                  disabled={busy}
                  aria-pressed={selected === item.id}
                  className={
                    "mb-2 block w-full break-words rounded-xl border p-3 text-left text-sm font-medium " +
                    (selected === item.id
                      ? "border-blue-500 bg-blue-50 text-blue-900"
                      : "border-slate-200 bg-white hover:border-blue-400")
                  }
                  onClick={() => {
                    track("select");
                    setNotice("");
                    setError("");
                    setParams({ candidate: item.id });
                  }}
                >
                  {item.title}
                  <span className="mt-1 block font-mono text-xs text-slate-500">
                    #{item.fingerprint.slice(0, 8)}
                  </span>
                </button>
              ))}
              {queue?.total === 0 && (
                <p className="p-3 text-sm">No assemblies in this queue.</p>
              )}
            </div>
            {queue && queue.total > 20 && (
              <div className="flex justify-between">
                <button
                  disabled={busy || !offset}
                  className={button}
                  onClick={() => filter(status, offset - 20)}
                >
                  Previous
                </button>
                <button
                  className={button}
                  disabled={busy || offset + 20 >= queue.total}
                  onClick={() => filter(status, offset + 20)}
                >
                  Next
                </button>
              </div>
            )}
          </aside>
          {detail && detail.id === selected ? (
            <section className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
              <p className="text-sm font-bold text-blue-700">
                {states[detail.status]}
              </p>
              <h2 className="mt-1 break-words text-xl font-bold">
                {detail.title}
              </h2>
              <div className="my-3 flex flex-wrap gap-2">
                {[
                  "Assembly",
                  ...(detail.recipe.alternate ? ["Alternate pose"] : []),
                  ...(detail.source ? ["In model"] : []),
                ].map((label) => (
                  <button
                    key={label}
                    aria-pressed={view === label}
                    className={
                      button +
                      (view === label ? " bg-slate-900 text-white" : "")
                    }
                    onClick={() => {
                      track(label);
                      setView(label);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <Preview key={detail.id + view} detail={detail} view={view} />
              <p className="my-3 text-sm text-slate-600">
                {view === "In model"
                  ? "Orange marks the assembly in its original model."
                  : detail.recipe.alternate
                  ? "Two isolated poses passed checks" +
                    (detail.recipe.angles
                      ? " at " + detail.recipe.angles.join("° and ") + "°"
                      : "") +
                    ". Motion between them is untested."
                  : "Only this configuration was checked."}
              </p>
              <label className="block text-sm font-semibold">
                Private review note
                <textarea
                  value={note}
                  maxLength={500}
                  onChange={(e) => setNote(e.target.value)}
                  className="mt-1 block w-full rounded-lg border border-slate-300 p-2 font-normal"
                />
              </label>
              <div className="mt-4 flex flex-wrap gap-2">
                {actions[detail.status].map((next) => (
                  <button
                    disabled={busy || !!error}
                    key={next}
                    className={
                      button +
                      (next === "approved" ? " bg-blue-700 text-white" : "")
                    }
                    onClick={() => decide(next)}
                  >
                    {next === "approved"
                      ? "Approve for Pip"
                      : next === "disabled"
                      ? "Disable"
                      : next === "rejected"
                      ? "Reject"
                      : states[next]}
                  </button>
                ))}
              </div>
            </section>
          ) : !error && (!queue || selected) ? (
            <p>Loading assembly…</p>
          ) : null}
        </div>
      </div>
    </main>
  );
}

function Preview({ detail, view }: { detail: Detail; view: string }) {
  const highlighted = new Set(detail.indices);
  const lines =
    view === "In model" && detail.source
      ? detail.source.map((line, i) =>
          line.replace(/^1\s+\d+/, highlighted.has(i + 1) ? "1 25" : "1 71")
        )
      : view === "Alternate pose" && detail.recipe.alternate
      ? detail.recipe.alternate
      : detail.recipe.drawing;
  const [mpd, setMpd] = useState<string>();
  const [failed, setFailed] = useState(false);
  const { session } = useAuth();
  const drawing = lines.join("\n");
  useEffect(() => {
    const controller = new AbortController();
    LdrToMpdApiService.convertLdrToMpd(
      drawing,
      "assembly.ldr",
      session?.access_token,
      controller.signal
    )
      .then((result) => {
        if (!controller.signal.aborted) setMpd(result.mpd_content);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [drawing, session?.access_token]);
  return (
    <div className="relative h-72 overflow-hidden rounded-xl bg-slate-100 sm:h-96">
      {mpd ? (
        <ThreeLDRViewer
          className="h-full w-full"
          modelContent={mpd}
          autoRotate={false}
          showModelControls={false}
        />
      ) : (
        <p className="p-4">
          {failed
            ? "Preview unavailable. Reload to try again."
            : "Loading parts…"}
        </p>
      )}
    </div>
  );
}
