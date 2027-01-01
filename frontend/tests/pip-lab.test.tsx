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
    await click("Find references");
    expect(host.textContent).toContain("Use example builds");
    await click("Brief & setup");
    async function changeEngine(model: string) {
      await act(async () => {
        const engine = host.querySelector("label select") as HTMLSelectElement;
        engine.value = model;
        engine.dispatchEvent(new Event("change", { bubbles: true }));
      });
    }
    await changeEngine("premium");
    await click("Find references");
    expect(host.textContent).toContain("reviewed construction library");
    expect(host.textContent).not.toContain("Search for reference images");
    await click("Brief & setup");
    await changeEngine(config.model);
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
