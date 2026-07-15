import { describe, expect, it } from "vitest";
import {
  claimDeliveryId,
  compactEventJson,
  isNoActionReply,
  NO_ACTION_TOKEN,
} from "../server/triggers.js";

describe("trigger helpers", () => {
  it("treats the bare sentinel as a no-action reply", () => {
    expect(isNoActionReply(NO_ACTION_TOKEN)).toBe(true);
    expect(isNoActionReply("  no_action  ")).toBe(true);
  });

  it("treats a sentinel with trailing explanation as a no-action reply", () => {
    expect(isNoActionReply("NO_ACTION — sender didn't match the filter")).toBe(true);
  });

  it("does not skip normal results", () => {
    expect(isNoActionReply("Your landlord emailed about rent.")).toBe(false);
    expect(isNoActionReply(undefined)).toBe(false);
    expect(isNoActionReply("")).toBe(false);
    // Sentinel mentioned mid-reply is a real reply, not a skip.
    expect(isNoActionReply("I decided NO_ACTION was wrong here")).toBe(false);
  });

  it("truncates oversized event payloads", () => {
    const big = { data: "x".repeat(10_000) };
    const json = compactEventJson(big, 100);
    expect(json.length).toBeLessThanOrEqual(100 + "…(truncated)".length);
    expect(json.endsWith("…(truncated)")).toBe(true);
  });

  it("serializes unserializable payloads to an empty object", () => {
    const cyclic: Record<string, unknown> = {};
    cyclic.self = cyclic;
    expect(compactEventJson(cyclic)).toBe("{}");
  });

  it("dedups webhook delivery ids", () => {
    expect(claimDeliveryId("evt_abc")).toBe(true);
    expect(claimDeliveryId("evt_abc")).toBe(false);
    expect(claimDeliveryId("evt_def")).toBe(true);
    // Empty ids can't be deduped — always claimable.
    expect(claimDeliveryId("")).toBe(true);
    expect(claimDeliveryId("")).toBe(true);
  });
});
