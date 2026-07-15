import { describe, expect, it } from "vitest";
import { hourMinute24, isDigestDue, normalizeDigestTime } from "../server/digest.js";

describe("digest time handling", () => {
  it("normalizes valid times to zero-padded 24h", () => {
    expect(normalizeDigestTime("8:05")).toBe("08:05");
    expect(normalizeDigestTime(" 18:30 ")).toBe("18:30");
    expect(normalizeDigestTime("00:00")).toBe("00:00");
  });

  it("rejects invalid times", () => {
    expect(normalizeDigestTime("25:00")).toBeNull();
    expect(normalizeDigestTime("8am")).toBeNull();
    expect(normalizeDigestTime("08:60")).toBeNull();
    expect(normalizeDigestTime("")).toBeNull();
  });

  it("formats 24h HH:MM in a target timezone", () => {
    // 2026-01-15T14:30:00Z is 08:30 in Chicago (CST, UTC-6).
    const d = new Date("2026-01-15T14:30:00Z");
    expect(hourMinute24("America/Chicago", d)).toBe("08:30");
    expect(hourMinute24("UTC", d)).toBe("14:30");
  });
});

describe("digest due check", () => {
  const base = {
    enabled: true,
    time: "08:00",
    isoDate: "2026-07-15",
    lastRunDate: null as string | null,
  };

  it("fires at/after the configured time when it hasn't run today", () => {
    expect(isDigestDue({ ...base, hourMinute: "08:00" })).toBe(true);
    expect(isDigestDue({ ...base, hourMinute: "09:15" })).toBe(true);
  });

  it("does not fire before the configured time", () => {
    expect(isDigestDue({ ...base, hourMinute: "07:59" })).toBe(false);
  });

  it("does not double-fire on the same local date", () => {
    expect(isDigestDue({ ...base, hourMinute: "09:00", lastRunDate: "2026-07-15" })).toBe(false);
    expect(isDigestDue({ ...base, hourMinute: "09:00", lastRunDate: "2026-07-14" })).toBe(true);
  });

  it("never fires when disabled", () => {
    expect(isDigestDue({ ...base, enabled: false, hourMinute: "09:00" })).toBe(false);
  });
});
