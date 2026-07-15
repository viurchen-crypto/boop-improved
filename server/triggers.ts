// Event-trigger firing engine — the "when X happens" counterpart to the
// cron-based automation loop in automations.ts. Two event sources feed it:
//   • Composio webhook events (any toolkit trigger the user subscribed to),
//     dispatched from the /composio/webhook route.
//   • Location events posted by the user's phone to /context/location.
// Each matching enabled trigger spawns the same execution-agent pipeline
// automations use; results are pushed back to iMessage unless the sub-agent
// reports the trigger's filter condition wasn't met.
import { api } from "../convex/_generated/api.js";
import { convex } from "./convex-client.js";
import { spawnExecutionAgent } from "./execution-agent.js";
import { sendImessage } from "./sendblue.js";
import { broadcast } from "./broadcast.js";

// Sentinel the sub-agent replies with when a trigger's filter condition is
// not met. The run is recorded as "skipped" and the user is not notified.
export const NO_ACTION_TOKEN = "NO_ACTION";

const EVENT_JSON_CAP = 4000;

function randomId(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

// Bounded FIFO dedup on webhook delivery ids, mirroring the pattern in
// proactive-email.ts. Composio only retries on non-2xx, but double-fires
// happen around subscription updates; without this each one would spawn a
// duplicate agent and a duplicate iMessage.
const DEDUP_CAP = 1024;
const seenDeliveryIds = new Set<string>();
export function claimDeliveryId(id: string): boolean {
  if (!id) return true;
  if (seenDeliveryIds.has(id)) return false;
  if (seenDeliveryIds.size >= DEDUP_CAP) {
    const oldest = seenDeliveryIds.values().next().value;
    if (oldest !== undefined) seenDeliveryIds.delete(oldest);
  }
  seenDeliveryIds.add(id);
  return true;
}

export interface TriggerRow {
  triggerId: string;
  name: string;
  task: string;
  integrations: string[];
  source: "composio" | "location";
  toolkit?: string;
  triggerSlug?: string;
  place?: string;
  locationEvent?: "arrived" | "left";
  filter?: string;
  enabled: boolean;
  conversationId?: string;
  notifyConversationId?: string;
}

export function compactEventJson(payload: unknown, cap = EVENT_JSON_CAP): string {
  let json: string;
  try {
    json = JSON.stringify(payload ?? {});
  } catch {
    json = "{}";
  }
  return json.length > cap ? json.slice(0, cap) + "…(truncated)" : json;
}

// The sub-agent sometimes wraps the sentinel ("NO_ACTION — sender didn't
// match"). Treat any reply that begins with it as a skip.
export function isNoActionReply(result: string | undefined): boolean {
  return (result ?? "").trim().toUpperCase().startsWith(NO_ACTION_TOKEN);
}

function buildTriggerTask(t: TriggerRow, eventDescription: string, eventJson: string): string {
  const filterBlock = t.filter
    ? `\nCondition to check FIRST: ${t.filter}\nIf the condition is NOT met by this event, reply with exactly ${NO_ACTION_TOKEN} and do nothing else — no tools, no drafts.\n`
    : "";
  return (
    `EVENT TRIGGER "${t.name}" fired: ${eventDescription}\n` +
    `Event payload (JSON, may be truncated):\n${eventJson}\n` +
    filterBlock +
    `\nTask: ${t.task}`
  );
}

async function runTrigger(
  t: TriggerRow,
  eventDescription: string,
  eventJson: string,
): Promise<void> {
  const runId = randomId("trun");
  await convex.mutation(api.triggers.createRun, {
    runId,
    triggerId: t.triggerId,
    event: eventJson,
  });
  broadcast("trigger_started", { triggerId: t.triggerId, runId, name: t.name });

  try {
    const res = await spawnExecutionAgent({
      task: buildTriggerTask(t, eventDescription, eventJson),
      integrations: t.integrations,
      conversationId: t.conversationId,
      name: `trigger:${t.name}`,
    });

    const skipped = res.status === "completed" && isNoActionReply(res.result);
    await convex.mutation(api.triggers.updateRun, {
      runId,
      status: skipped ? "skipped" : res.status === "completed" ? "completed" : "failed",
      result: res.result,
      agentId: res.agentId,
    });

    if (!skipped && res.status === "completed" && t.notifyConversationId && res.result) {
      if (t.notifyConversationId.startsWith("sms:")) {
        const number = t.notifyConversationId.slice(4);
        await sendImessage(number, `[${t.name}]\n\n${res.result}`);
      }
      await convex.mutation(api.messages.send, {
        conversationId: t.notifyConversationId,
        role: "assistant",
        content: `[${t.name}]\n\n${res.result}`,
      });
    }

    broadcast(skipped ? "trigger_skipped" : "trigger_completed", {
      triggerId: t.triggerId,
      runId,
    });
  } catch (err) {
    await convex.mutation(api.triggers.updateRun, {
      runId,
      status: "failed",
      error: String(err),
    });
    broadcast("trigger_failed", { triggerId: t.triggerId, runId, error: String(err) });
  }

  await convex.mutation(api.triggers.markFired, {
    triggerId: t.triggerId,
    lastFiredAt: Date.now(),
  });
}

async function enabledTriggers(source: "composio" | "location"): Promise<TriggerRow[]> {
  return (await convex.query(api.triggers.list, {
    enabledOnly: true,
    source,
  })) as TriggerRow[];
}

// Dispatched (fire-and-forget) from the verified /composio/webhook route for
// every event, alongside the hardcoded Gmail proactive watcher — the two
// coexist: proactive is an opinionated classifier, this fires only triggers
// the user explicitly created.
export async function handleComposioTriggerEvent(event: {
  triggerSlug?: string;
  payload?: Record<string, unknown>;
}): Promise<void> {
  const slug = event.triggerSlug;
  if (!slug) return;
  const matching = (await enabledTriggers("composio")).filter(
    (t) => (t.triggerSlug ?? "").toUpperCase() === slug.toUpperCase(),
  );
  if (matching.length === 0) return;
  const eventJson = compactEventJson(event.payload);
  console.log(`[triggers] ${slug} → firing ${matching.length} trigger(s)`);
  for (const t of matching) {
    runTrigger(t, `a "${slug}" event arrived from ${t.toolkit ?? "an integration"}`, eventJson).catch(
      (err) => console.error(`[triggers] run failed for ${t.triggerId}`, err),
    );
  }
}

// Fired from POST /context/location when the user's phone reports a
// geofence transition for a named place.
export async function handleLocationEvent(opts: {
  place: string;
  event: "arrived" | "left";
}): Promise<void> {
  const place = opts.place.trim().toLowerCase();
  const matching = (await enabledTriggers("location")).filter(
    (t) =>
      (t.place ?? "").trim().toLowerCase() === place &&
      (t.locationEvent ?? "arrived") === opts.event,
  );
  if (matching.length === 0) return;
  const eventJson = compactEventJson({ place: opts.place, event: opts.event, at: Date.now() });
  console.log(`[triggers] location ${opts.event}:${place} → firing ${matching.length} trigger(s)`);
  for (const t of matching) {
    runTrigger(t, `the user ${opts.event === "arrived" ? "arrived at" : "left"} "${opts.place}"`, eventJson).catch(
      (err) => console.error(`[triggers] run failed for ${t.triggerId}`, err),
    );
  }
}
