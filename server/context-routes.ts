// Location context endpoint. An iOS Shortcut (Automation → "When I arrive
// at / leave [place]" → Get Contents of URL) POSTs named-place geofence
// transitions here. Boop stores the latest place as ambient context for the
// interaction agent and fires any matching location triggers.
//
// The route is publicly reachable (the phone posts through ngrok / the
// public URL), so it is gated by a shared secret: requests must carry the
// value of BOOP_LOCATION_SECRET in the `x-boop-secret` header. The endpoint
// is disabled entirely when the env var is unset.
import express from "express";
import { timingSafeEqual } from "node:crypto";
import { api } from "../convex/_generated/api.js";
import { convex } from "./convex-client.js";
import { broadcast } from "./broadcast.js";
import { handleLocationEvent } from "./triggers.js";

export const LOCATION_CONTEXT_SETTINGS_KEY = "location_context";

export interface LocationContext {
  place: string;
  event: "arrived" | "left";
  at: number;
}

function secretMatches(provided: string | undefined): boolean {
  const expected = process.env.BOOP_LOCATION_SECRET;
  if (!expected || !provided) return false;
  const a = Buffer.from(provided);
  const b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function getLocationContext(): Promise<LocationContext | null> {
  try {
    const raw = await convex.query(api.settings.get, {
      key: LOCATION_CONTEXT_SETTINGS_KEY,
    });
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<LocationContext>;
    if (typeof parsed.place !== "string" || typeof parsed.at !== "number") return null;
    return {
      place: parsed.place,
      event: parsed.event === "left" ? "left" : "arrived",
      at: parsed.at,
    };
  } catch {
    return null;
  }
}

// Human-readable line for the interaction agent's system prompt, or null
// when there's nothing fresh enough to be useful.
export function describeLocationContext(
  ctx: LocationContext | null,
  now = Date.now(),
): string | null {
  if (!ctx) return null;
  const ageMs = now - ctx.at;
  if (ageMs > 12 * 60 * 60 * 1000) return null; // stale — phone likely stopped reporting
  const mins = Math.max(1, Math.round(ageMs / 60_000));
  const ago = mins < 60 ? `${mins}m ago` : `${Math.round(mins / 60)}h ago`;
  return ctx.event === "arrived"
    ? `User location context: at "${ctx.place}" (arrived ${ago}).`
    : `User location context: left "${ctx.place}" ${ago} (current place unknown).`;
}

export function createContextRouter(): express.Router {
  const router = express.Router();

  router.post("/location", async (req, res) => {
    if (!process.env.BOOP_LOCATION_SECRET) {
      res.status(503).json({ error: "location context disabled (BOOP_LOCATION_SECRET not set)" });
      return;
    }
    if (!secretMatches(req.get("x-boop-secret"))) {
      res.status(401).json({ error: "invalid secret" });
      return;
    }
    const body = (req.body ?? {}) as { place?: unknown; event?: unknown };
    const place = typeof body.place === "string" ? body.place.trim() : "";
    const event = body.event === "left" ? "left" : "arrived";
    if (!place || place.length > 100) {
      res.status(400).json({ error: "place (string, ≤100 chars) required" });
      return;
    }

    const ctx: LocationContext = { place, event, at: Date.now() };
    await convex.mutation(api.settings.set, {
      key: LOCATION_CONTEXT_SETTINGS_KEY,
      value: JSON.stringify(ctx),
    });
    broadcast("location_context", ctx);
    // Ack before firing triggers — the Shortcut shouldn't wait on agents.
    res.json({ ok: true });

    handleLocationEvent({ place, event }).catch((err) =>
      console.error("[context] location trigger dispatch failed", err),
    );
  });

  return router;
}
