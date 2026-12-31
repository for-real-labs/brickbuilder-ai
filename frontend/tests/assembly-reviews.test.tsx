import React, { act } from "react";
import { createRoot } from "react-dom/client";
let root: ReturnType<typeof createRoot>;
async function click(label: string) {
  const button = [...document.querySelectorAll("button")].find(
    (b) => b.textContent === label
  )!;
  await act(async () => button.click());
}

import { MemoryRouter, Route, Routes } from "react-router-dom";
import { it, expect, vi, afterEach } from "vitest";
import AssemblyReviews from "../src/pages/AssemblyReviews";
const { auth, api } = vi.hoisted(() => ({ auth: vi.fn(), api: vi.fn() }));
vi.mock("../src/contexts/AuthContext", () => ({ useAuth: auth }));
vi.mock("../src/services/apiFetch", () => ({ authenticatedApiFetch: api }));
vi.mock("../src/services/pipAgentApi", () => ({
  BUILDER_API_BASE_URL: "/api",
}));
vi.mock("../src/services/ldrToMpdApi", () => ({
  LdrToMpdApiService: {
    convertLdrToMpd: async (text: string) => ({ mpd_content: text }),
  },
}));
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }));
vi.mock("../src/components/ThreeLDRViewer", () => ({
  ThreeLDRViewer: ({ modelContent }: { modelContent: string }) => (
    <pre>{modelContent}</pre>
  ),
}));
async function open(email?: string) {
  auth.mockReturnValue({ session: { user: email ? { email } : undefined } });
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () =>
    root.render(
      <MemoryRouter initialEntries={["/admin/assembly-reviews?candidate=abc"]}>
        <Routes>
          <Route path="/" element={<div>Home</div>} />
          <Route path="/admin/assembly-reviews" element={<AssemblyReviews />} />
        </Routes>
      </MemoryRouter>
    )
  );
}
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.clearAllMocks();
});
it.each([undefined, "other@example.com"])(
  "blocks review access for %s",
  async (email) => {
    await open(email);
    expect(document.body.textContent).toContain("Home");
    expect(api).not.toHaveBeenCalled();
  }
);
it("only approves the reviewed version after an explicit click", async () => {
  const row = {
    id: "abc",
    status: "pending",
    title: "Hinge",
    revision: 2,
    note: "",
    fingerprint: "a".repeat(64),
    recipe: { drawing: ["1 4 leaf"], alternate: ["1 4 raised"] },
    source: ["1 4 base", "1 4 leaf"],
    indices: [2],
  };
  api.mockImplementation(async (url: string) => ({
    ok: true,
    json: async () => (url.includes("?") ? { items: [row], total: 1 } : row),
  }));
  await open("jakejohnson3700@gmail.com");
  await click("Alternate pose");
  expect(document.body.textContent).toContain("1 4 raised");
  await click("In model");
  expect(document.body.textContent).toContain("1 71 base\n1 25 leaf");
  expect(api.mock.calls.every((call) => !call[1])).toBe(true);
  await click("Approve for Pip");

  expect(api).toHaveBeenCalledWith(
    "/api/admin/assembly-reviews/abc",
    expect.objectContaining({ method: "POST" })
  );
  expect(JSON.parse(api.mock.calls[2][1].body)).toEqual({
    revision: 2,
    fingerprint: row.fingerprint,
    status: "approved",
    note: "",
  });
});
