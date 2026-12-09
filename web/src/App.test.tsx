import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";

const status = {
  service: "citeflow",
  version: "0.1.0",
  provider: "ollama",
  model: "qwen3:8b",
  allow_hosted: false,
  synthetic_data: true,
  model_reachable: null,
  database: null,
  mcp_server: null,
  spend_usd_today: null,
};
const user = { id: 2, username: "rev1", role: "reviewer" };
const task = {
  id: 7,
  email_id: "msg-0001",
  from_name: "<b>Lakeview</b>",
  subject: "Invoice LW2651",
  status: "awaiting_approval",
  stop_reason: null,
  created_at: "2026-12-09T10:00:00Z",
  updated_at: "2026-12-09T10:05:00Z",
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** A fake API: `me` answers 401 until a login with the right password. */
function fakeApi() {
  let loggedIn = false;
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/status") return json(status);
    if (url === "/api/auth/login") {
      const body = JSON.parse(String(init?.body)) as { password: string };
      if (body.password !== "right-password") {
        return json(
          {
            error: {
              code: "bad_login",
              message: "The username or password is wrong.",
              request_id: "r1",
            },
          },
          401,
        );
      }
      loggedIn = true;
      return json(user);
    }
    if (!loggedIn) {
      return json(
        {
          error: {
            code: "not_logged_in",
            message: "Log in first.",
            request_id: "r2",
          },
        },
        401,
      );
    }
    if (url === "/api/auth/me") return json(user);
    if (url.startsWith("/api/tasks")) return json([task]);
    return json(
      { error: { code: "not_found", message: "No.", request_id: "r3" } },
      404,
    );
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("App", () => {
  it("logs in after a wrong password and shows the queue with untrusted text as text", async () => {
    fakeApi();
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Username"), {
      target: { value: "rev1" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The username or password is wrong.",
    );
    expect(screen.getByLabelText("Password")).toHaveAttribute(
      "aria-invalid",
      "true",
    );

    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "right-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("link", { name: "Task 7" })).toHaveAttribute(
      "href",
      "#/tasks/7",
    );
    expect(screen.getByText("<b>Lakeview</b>")).toBeInTheDocument(); // shown, not parsed
    expect(screen.getAllByText("Needs decision").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Demo data/).length).toBeGreaterThan(0);
  });

  it("shows the login when there is no session", async () => {
    fakeApi();
    render(<App />);
    expect(
      await screen.findByRole("button", { name: "Log in" }),
    ).toBeDisabled();
  });
});
