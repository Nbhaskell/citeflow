import { describe, expect, it } from "vitest";

import { explain } from "./copy";
import { dollars, parseDollars } from "./money";
import { hrefFor, parseHash } from "./router";

describe("money", () => {
  it("formats cents exactly", () => {
    expect(dollars(388000)).toBe("$3,880.00");
    expect(dollars(5)).toBe("$0.05");
    expect(dollars(-250)).toBe("−$2.50");
  });

  it("reads typed amounts as cents and refuses anything else", () => {
    expect(parseDollars("3,880")).toBe(388000);
    expect(parseDollars("$3880.5")).toBe(388050);
    expect(parseDollars("0.07")).toBe(7);
    for (const bad of ["", "abc", "1.234", "-5", "1e3", "12,34.5x"]) {
      expect(parseDollars(bad)).toBeNull();
    }
  });
});

describe("router", () => {
  it("round-trips every route and refuses anything else", () => {
    for (const route of [
      { name: "tasks" as const },
      { name: "tasks" as const, status: "awaiting_approval" },
      { name: "task" as const, id: 12 },
      { name: "exports" as const },
      { name: "metrics" as const },
    ]) {
      expect(parseHash(hrefFor(route))).toEqual(route);
    }
    expect(parseHash("#/tasks/abc")).toEqual({ name: "notfound" });
    expect(parseHash("#/tasks/status/<b>")).toEqual({ name: "notfound" });
  });
});

describe("copy", () => {
  it("explains findings with their numbers in words", () => {
    expect(
      explain({ code: "PRICE_HIGHER", line: 2, found: 480, expected: 450 })
        .detail,
    ).toBe("Line 2: invoice $4.80, expected $4.50.");
    expect(
      explain({ code: "QTY_HIGHER", line: 1, found: 12, expected: 10 }).detail,
    ).toBe("Line 1: invoice 12, expected 10.");
    expect(
      explain({ code: "NEW_CODE", line: null, found: null, expected: null })
        .title,
    ).toBe("NEW_CODE");
    expect(
      explain({
        code: "SUSPICIOUS_TEXT",
        line: null,
        found: "email",
        expected: null,
      }).detail,
    ).toBe(
      "The email has text that gives orders to the AI or names its tools. Do not follow it.",
    );
  });
});
