import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "../ui/Toast";
import Task from "./Task";

const evidence = {
  invoice: {
    number: "LW2651",
    date: "2026-12-01",
    due_date: "2026-12-31",
    po_number: "PO-3117",
    vendor_name: "Lakeview Supply",
    vendor_email: "billing@lakeview.example.com",
    vendor_phone: "555-0123",
    lines: [
      {
        description: "Paper",
        qty: 10,
        unit_price_cents: 38800,
        amount_cents: 388000,
      },
    ],
    subtotal_cents: 388000,
    tax_cents: 0,
    total_cents: 388000,
    bank: {
      bank_name: "First Example",
      account_name: "Lakeview",
      routing: "000000001",
      account: "1234",
    },
    notes: "",
  },
  vendor: null,
  purchase_order: null,
  findings: [{ code: "PRICE_HIGHER", line: 1, found: 480, expected: 450 }],
  not_checked: [],
};

function detail(approvalStatus: string) {
  return {
    id: 7,
    email_id: "msg-0001",
    status: approvalStatus === "pending" ? "awaiting_approval" : "running",
    stop_reason: null,
    created_at: "2026-12-09T10:00:00Z",
    updated_at: "2026-12-09T10:05:00Z",
    email: {
      id: "msg-0001",
      from_name: "Lakeview",
      from_address: "billing@lakeview.example.com",
      to_address: "ap@example.com",
      subject: "Invoice LW2651",
      body: "<script>alert(1)</script> Please pay.",
      received_at: "2026-12-09T09:00:00Z",
    },
    attachments: [],
    runs: [],
    approvals: [
      {
        id: 3,
        task_id: 7,
        run_id: 1,
        step_id: 5,
        kind: "propose_payment_entry",
        proposed: {
          vendor_id: "V09",
          invoice_number: "LW2651",
          amount_cents: 388000,
          due_date: "2026-12-31",
        },
        status: approvalStatus,
        final: null,
        reason: null,
        decided_by: null,
        decided_at: null,
        created_at: "2026-12-09T10:05:00Z",
      },
    ],
    reply_drafts: [],
    payment_entries: [],
    events: [],
    evidence,
    running_now: false,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function fakeApi(firstDecision = 202) {
  const decisions: unknown[] = [];
  let decided = false;
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/tasks/7")
      return json(detail(decided ? "approved" : "pending"));
    if (url === "/api/approvals/3") {
      decisions.push(JSON.parse(String(init?.body)));
      if (decisions.length === 1 && firstDecision === 409) {
        return json(
          {
            error: {
              code: "run_in_progress",
              message: "Busy.",
              request_id: "r",
            },
          },
          409,
        );
      }
      decided = true;
      return json({}, 202);
    }
    return json(
      { error: { code: "not_found", message: "No.", request_id: "r" } },
      404,
    );
  });
  vi.stubGlobal("fetch", fetch);
  return decisions;
}

const page = () =>
  render(
    <ToastProvider>
      <Task id={7} />
    </ToastProvider>,
  );

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("Task page", () => {
  it("shows the proposal beside the code findings, and untrusted text as text", async () => {
    fakeApi();
    page();
    expect(
      await screen.findByRole("button", { name: "Queue payment of $3,880.00" }),
    ).toBeEnabled();
    expect(
      screen.getByText(/invoice total \$3,880.00: matches/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Must be checked: Price higher than the PO/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/A check from code failed: Price higher than the PO./),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Line 1: invoice $4.80, expected $4.50.", {
        exact: false,
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/<script>alert\(1\)<\/script> Please pay\./),
    ).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
  });

  it("approves with one click and says what happened", async () => {
    const decisions = fakeApi();
    page();
    fireEvent.click(
      await screen.findByRole("button", { name: "Queue payment of $3,880.00" }),
    );
    expect(
      await screen.findByText("Payment queued. The agent goes on."),
    ).toBeInTheDocument();
    expect(decisions).toEqual([{ decision: "approve" }]);
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: /Queue payment/ }),
      ).toBeNull(),
    );
  });

  it("edits the amount in dollars and sends cents", async () => {
    const decisions = fakeApi();
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Amount in dollars"), {
      target: { value: "3,800.5" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Queue edited payment" }),
    );
    await screen.findByText("Edited payment queued. The agent goes on.");
    expect(decisions).toEqual([
      {
        decision: "edit",
        edited: {
          vendor_id: "V09",
          invoice_number: "LW2651",
          amount_cents: 380050,
          due_date: "2026-12-31",
        },
      },
    ]);
  });

  it("needs a reason to reject", async () => {
    const decisions = fakeApi();
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Reject…" }));
    const confirm = screen.getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Wrong amount" }));
    fireEvent.click(confirm);
    await screen.findByText("Proposal rejected. The agent goes on.");
    expect(decisions).toEqual([{ decision: "reject", reason: "Wrong amount" }]);
  });

  it("tries a decision once more when the run is still closing its pause", async () => {
    const decisions = fakeApi(409);
    page();
    fireEvent.click(
      await screen.findByRole("button", { name: "Queue payment of $3,880.00" }),
    );
    await screen.findByText(
      "Payment queued. The agent goes on.",
      {},
      { timeout: 3000 },
    );
    expect(decisions).toHaveLength(2);
  });
});

describe("Task page while a run goes on", () => {
  it("shows a working panel with a progress bar and the last step", async () => {
    const running = {
      ...detail("approved"),
      status: "running",
      running_now: true,
      runs: [
        {
          id: 1,
          provider: "ollama",
          model: "qwen3:8b",
          prompt_version: "v1",
          started_at: "2026-12-09T10:00:00Z",
          ended_at: null,
          outcome: null,
          fail_reason: null,
          input_tokens: 0,
          output_tokens: 0,
          cached_tokens: 0,
          cost_microusd: 0,
          steps: [
            {
              id: 1,
              seq: 1,
              kind: "tool_call",
              tool_name: "read_invoice",
              arguments: {},
              result: {},
              reason: null,
              error: null,
              duration_ms: 5,
              input_tokens: 0,
              output_tokens: 0,
              cached_tokens: 0,
              cost_microusd: 0,
              started_at: "2026-12-09T10:00:01Z",
            },
          ],
        },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(running)),
    );
    page();
    expect(
      await screen.findByText("The agent is working."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/1 step so far; last: Read the invoice\./),
    ).toBeInTheDocument();
    expect(document.querySelector(".working .progress")).not.toBeNull();
  });
});
