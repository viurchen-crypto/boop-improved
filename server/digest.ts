// Daily digest — one proactive morning boop that fuses pending drafts,
// yesterday's automation/trigger runs, and (when connected) calendar +
// inbox highlights into a single iMessage. Off by default; toggled via the
// `digest_enabled` / `digest_time` settings (the dispatcher exposes a
// configure_digest tool, and POST /digest/run fires one manually).
//
// The feedback loop is free: the digest lands in the user's normal
// conversation, so a reply like "less email stuff" flows through the
// dispatcher, gets written to preference memory, and the next digest's
// task includes those preferences.
import { api } from "../convex/_generated/api.js";
import { convex } from "./convex-client.js";
import { spawnExecutionAgent, availableIntegrations } from "./execution-agent.js";
import { sendImessage } from "./sendblue.js";
import { broadcast } from "./broadcast.js";
import { describeUserNow } from "./timezone-config.js";

export const DIGEST_ENABLED_KEY = "digest_enabled";
export const DIGEST_TIME_KEY = "digest_time";
const DIGEST_LAST_DATE_KEY = "digest_last_date";
const DEFAULT_TIME = "08:00";

export interface DigestSettings {
  enabled: boolean;
  time: string; // "HH:MM", user-local
}

export async function getDigestSettings(): Promise<DigestSettings> {
  const [enabledRaw, timeRaw] = await Promise.all([
    convex.query(api.settings.get, { key: DIGEST_ENABLED_KEY }),
    convex.query(api.settings.get, { key: DIGEST_TIME_KEY }),
  ]);
  return {
    enabled: enabledRaw === "true",
    time: normalizeDigestTime(timeRaw ?? "") ?? DEFAULT_TIME,
  };
}

export function normalizeDigestTime(input: string): string | null {
  const m = input.trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  return `${String(h).padStart(2, "0")}:${String(min).padStart(2, "0")}`;
}

// 24h "HH:MM" in the given IANA timezone — describeUserNow().hourMinute is
// 12-hour ("8:05 AM") and unusable for string comparison.
export function hourMinute24(timezone: string, d = new Date()): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(d);
}

// "HH:MM" strings compare correctly as strings once zero-padded.
export function isDigestDue(opts: {
  enabled: boolean;
  time: string;
  hourMinute: string;
  isoDate: string;
  lastRunDate: string | null;
}): boolean {
  if (!opts.enabled) return false;
  if (opts.lastRunDate === opts.isoDate) return false;
  return opts.hourMinute >= opts.time;
}

async function preferenceLines(): Promise<string[]> {
  try {
    const rows = await convex.query(api.memoryRecords.list, {
      segment: "preference",
      lifecycle: "active",
      limit: 20,
    });
    return rows.map((r: { content: string }) => r.content);
  } catch {
    return [];
  }
}

async function recentRunSummaries(sinceMs: number): Promise<string[]> {
  const lines: string[] = [];
  try {
    const autoRuns = await convex.query(api.automations.recentRuns, { limit: 20 });
    for (const r of autoRuns) {
      if (r.startedAt < sinceMs) continue;
      lines.push(`automation run [${r.status}]: ${(r.result ?? r.error ?? "").slice(0, 200)}`);
    }
  } catch {
    /* digest degrades gracefully when a query is unavailable */
  }
  try {
    const trigRuns = await convex.query(api.triggers.recentRuns, { sinceMs, limit: 20 });
    for (const r of trigRuns) {
      if (r.status === "skipped") continue;
      lines.push(`trigger run [${r.status}]: ${(r.result ?? r.error ?? "").slice(0, 200)}`);
    }
  } catch {
    /* ditto */
  }
  return lines;
}

export async function runDigest(reason: "scheduled" | "manual" = "scheduled"): Promise<string | null> {
  const phoneRaw = process.env.BOOP_USER_PHONE?.trim();
  if (!phoneRaw) {
    console.warn("[digest] BOOP_USER_PHONE not set; digest has nowhere to go");
    return null;
  }
  const phone = phoneRaw.startsWith("+")
    ? phoneRaw
    : /^\d{10}$/.test(phoneRaw)
      ? `+1${phoneRaw}`
      : `+${phoneRaw}`;
  const conversationId = `sms:${phone}`;

  const tz = await describeUserNow();
  const available = availableIntegrations();
  const wanted = ["gmail", "googlecalendar", "google_calendar", "apple"];
  const integrations = wanted.filter((w) => available.includes(w));

  const [drafts, prefs, runLines] = await Promise.all([
    convex.query(api.drafts.pendingByConversation, { conversationId }),
    preferenceLines(),
    recentRunSummaries(Date.now() - 24 * 60 * 60 * 1000),
  ]);

  const draftLines = drafts.map(
    (d: { draftId: string; kind: string; summary: string }) =>
      `• [${d.draftId}] ${d.kind}: ${d.summary}`,
  );

  const task = [
    `DAILY DIGEST for ${tz.weekday} ${tz.isoDate} (user-local time ${tz.hourMinute}, ${tz.timezone}).`,
    `Compose ONE compact morning digest message for iMessage (under ~1200 chars). Sections to include, in order, skipping any that are empty:`,
    integrations.length > 0
      ? `1. Today at a glance — today's calendar events and any emails from the last ~18h that genuinely need attention (use the available integrations to look; skip marketing/noise).`
      : `1. Today at a glance — no calendar/email integrations are connected, so skip lookups.`,
    `2. Waiting on you — these drafts are staged and need a yes/no:\n${draftLines.join("\n") || "(none pending)"}`,
    `3. While you were away — notable results from the last 24h of scheduled/triggered runs:\n${runLines.join("\n") || "(none)"}`,
    `End with one short line inviting steering, e.g. "Reply to tweak what shows up here."`,
    prefs.length > 0
      ? `User preferences (respect these when choosing what to include):\n${prefs.map((p) => `- ${p}`).join("\n")}`
      : ``,
    `Plain text, iMessage-friendly, no markdown headers. Warm and brief — this is a boop, not a report.`,
  ]
    .filter(Boolean)
    .join("\n\n");

  broadcast("digest_started", { reason });
  const res = await spawnExecutionAgent({
    task,
    integrations,
    conversationId,
    name: "digest:daily",
  });

  if (res.status !== "completed" || !res.result) {
    console.error(`[digest] run failed: ${res.status}`);
    broadcast("digest_failed", { reason, status: res.status });
    return null;
  }

  await sendImessage(phone, res.result);
  await convex.mutation(api.messages.send, {
    conversationId,
    role: "assistant",
    content: res.result,
  });
  broadcast("digest_completed", { reason });
  return res.result;
}

export async function tickDigest(): Promise<void> {
  const settings = await getDigestSettings();
  if (!settings.enabled) return;
  const tz = await describeUserNow();
  const lastRunDate = await convex.query(api.settings.get, { key: DIGEST_LAST_DATE_KEY });
  if (
    !isDigestDue({
      enabled: settings.enabled,
      time: settings.time,
      hourMinute: hourMinute24(tz.timezone),
      isoDate: tz.isoDate,
      lastRunDate,
    })
  ) {
    return;
  }
  // Claim the date BEFORE running so a slow agent + the next tick can't
  // double-send. A failed run gives up that day's slot, which beats two
  // digests in one morning.
  await convex.mutation(api.settings.set, { key: DIGEST_LAST_DATE_KEY, value: tz.isoDate });
  console.log(`[digest] due (${settings.time} ${tz.timezone}) — running`);
  await runDigest("scheduled");
}

export function startDigestLoop(intervalMs = 60_000): () => void {
  const timer = setInterval(() => {
    tickDigest().catch((err) => console.error("[digest] tick error", err));
  }, intervalMs);
  return () => clearInterval(timer);
}
