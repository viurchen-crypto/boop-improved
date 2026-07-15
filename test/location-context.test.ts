import { describe, expect, it } from "vitest";
import { describeLocationContext } from "../server/context-routes.js";

describe("location context prompt line", () => {
  const now = Date.UTC(2026, 6, 15, 12, 0, 0);

  it("describes a fresh arrival", () => {
    const line = describeLocationContext(
      { place: "office", event: "arrived", at: now - 10 * 60_000 },
      now,
    );
    expect(line).toContain('at "office"');
    expect(line).toContain("10m ago");
  });

  it("describes a departure with unknown current place", () => {
    const line = describeLocationContext(
      { place: "gym", event: "left", at: now - 2 * 60 * 60_000 },
      now,
    );
    expect(line).toContain('left "gym"');
    expect(line).toContain("2h ago");
  });

  it("suppresses stale context", () => {
    const line = describeLocationContext(
      { place: "office", event: "arrived", at: now - 13 * 60 * 60_000 },
      now,
    );
    expect(line).toBeNull();
  });

  it("handles missing context", () => {
    expect(describeLocationContext(null, now)).toBeNull();
  });
});
