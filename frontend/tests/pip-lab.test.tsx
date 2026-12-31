import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import PipLab from "../src/pages/PipLab";

vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }));

it("keeps run prompts separate from the saved harness until restored", async () => {
  const host = document.createElement("div");
  const root = createRoot(host);
  const config = {
    model: "gpt-6.2-sol",
    prompt: "Boat",
    rounds: 4,
    budget: 1,
    parts: 200,
    effort: "medium",
    examples: true,
    design: "New design",
    review: "",
    search: "",
  };
  const index = {
    config,
    models: [config.model],
    runs: [{ id: "123", prompt: "Car", created: "2026-01-01" }],
  };
  const previous = {
    config: { ...config, design: "Older design" },
    status: "published",
    events: [
      {
        name: "Prompt",
        data: { system: "Captured prompt" },
        stage: "design",
        seconds: 1,
      },
      {
        name: "Reasoning summary",
        data: "Chose a low roof.",
        stage: "design",
        seconds: 2,
      },
    ],
  };
  const request = vi.fn(async (url: string, options: RequestInit) => ({
    ok: true,
    json: async () =>
      options.method === "PUT"
        ? JSON.parse(String(options.body))
        : url.endsWith("/123")
        ? previous
        : index,
  }));
  vi.stubGlobal("fetch", request);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  try {
    await act(async () => root.render(<PipLab />));
    async function click(text: string) {
      const button = Array.from(host.querySelectorAll("button")).find((b) =>
        b.textContent?.includes(text)
      );
      expect(button).toBeDefined();
      await act(async () => button!.click());
    }
    await click("Design");
    expect(host.querySelector("textarea")?.value).toBe("New design");
    expect(host.textContent).toContain("Captured prompt");
    expect(host.textContent).toContain("Chose a low roof.");
    await click("Load settings");
    expect(host.querySelector("textarea")?.value).toBe("Older design");
    await click("Save harness");
    expect(request).toHaveBeenLastCalledWith(
      expect.stringMatching(/pip-lab$/),
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify(previous.config),
      })
    );
  } finally {
    await act(async () => root.unmount());
    vi.unstubAllGlobals();
  }
});

it("offers Engineer with an optional parts list, targets $1 and requires a photo", async () => {
  const host = document.createElement("div");
  const root = createRoot(host);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({
        models: ["standard"],
        runs: [],
        config: {
          model: "standard",
          prompt: "Boat",
          rounds: 4,
          budget: 0.4,
          effort: "low",
          parts: 100,
        },
      }),
    }))
  );
  try {
    await act(async () => root.render(<PipLab />));
    const model = host.querySelector("select")!;
    await act(async () => {
      model.value = "pip-engineer";
      model.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(host.querySelector('input[type="file"]')).not.toBeNull();
    expect(
      host.querySelector<HTMLInputElement>('input[type="number"]')?.value
    ).toBe("1.9");
    expect(
      host.querySelector<HTMLInputElement>('input[type="number"]')?.max
    ).toBe("1.9");
    expect(
      host.querySelector<HTMLButtonElement>("button.primary")?.disabled
    ).toBe(true);
    expect(host.textContent).toContain("Anthropic");
    expect(host.querySelector('input[accept*=".csv"]')).not.toBeNull();
    expect(host.textContent).toContain("part,color,quantity");
  } finally {
    await act(async () => root.unmount());
    vi.unstubAllGlobals();
  }
});
