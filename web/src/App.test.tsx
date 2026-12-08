import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { components } from "./api/schema";

type Status = components["schemas"]["Status"];

const status: Status = {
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

function stubFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("shows a loading message first", () => {
    stubFetch(() => new Promise(() => {}));
    render(<App />);
    expect(screen.getByText("Checking the API…")).toBeInTheDocument();
  });

  it("shows the status, with unbuilt parts as not reported yet", async () => {
    stubFetch(async () => new Response(JSON.stringify(status), { status: 200 }));
    render(<App />);
    expect(await screen.findByText("qwen3:8b")).toBeInTheDocument();
    expect(screen.getByText("ollama")).toBeInTheDocument();
    expect(screen.getAllByText("not reported yet")).toHaveLength(4);
  });

  it("always shows the demo data label", async () => {
    stubFetch(async () => new Response(JSON.stringify(status), { status: 200 }));
    render(<App />);
    expect(
      screen.getByText(/Demo data\. All vendors, purchase orders, emails and invoices are invented\./),
    ).toBeInTheDocument();
  });

  it("shows a hosted-model label when hosted models are allowed", async () => {
    const hosted = { ...status, provider: "anthropic", model: "claude-x", allow_hosted: true };
    stubFetch(async () => new Response(JSON.stringify(hosted), { status: 200 }));
    render(<App />);
    expect(await screen.findByText(/Hosted model on/)).toBeInTheDocument();
  });

  it("shows an error for an error response", async () => {
    stubFetch(async () => new Response("{}", { status: 500 }));
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The API answered with an error (500).");
  });

  it("shows an error when the API is unreachable", async () => {
    stubFetch(async () => {
      throw new TypeError("Failed to fetch");
    });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The API is not reachable. Start it with python -m citeflow.",
    );
  });
});
