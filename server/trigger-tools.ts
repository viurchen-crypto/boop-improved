// MCP tools the interaction agent uses to manage event triggers — the
// "when X happens" siblings of the cron tools in automation-tools.ts.
import { z } from "zod";
import { api } from "../convex/_generated/api.js";
import { convex } from "./convex-client.js";
import { availableIntegrations } from "./execution-agent.js";
import {
  ensureTrigger,
  getComposio,
  listConnectedToolkits,
  listTriggerTypesForToolkit,
} from "./composio.js";
import { defineRuntimeTool } from "./runtimes/tool.js";
import { runtimeText, type RuntimeTool } from "./runtimes/types.js";

const NAMESPACE = "boop-triggers";

function randomId(prefix: string): string {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

export function createTriggerTools(conversationId: string): RuntimeTool[] {
  const integrationHint = availableIntegrations().join(", ") || "(none configured)";

  return [
    defineRuntimeTool(
      NAMESPACE,
      "list_trigger_types",
      `List the event types a Composio toolkit can fire (e.g. gmail → GMAIL_NEW_GMAIL_MESSAGE). ALWAYS call this before create_trigger for a composio source so you pass a real trigger_slug — never guess slugs.`,
      { toolkit: z.string().describe("Toolkit slug, e.g. 'gmail', 'github', 'linear'.") },
      async (args) => {
        if (!getComposio()) {
          return runtimeText("Composio is not configured — event triggers need COMPOSIO_API_KEY.", false);
        }
        const types = await listTriggerTypesForToolkit(args.toolkit.toLowerCase());
        if (types.length === 0) {
          return runtimeText(
            `No trigger types found for "${args.toolkit}" — the toolkit may not support events, or the slug is wrong.`,
          );
        }
        const lines = types.map((t) => `• ${t.slug} — ${t.name}: ${t.description}`);
        return runtimeText(lines.join("\n"));
      },
    ),

    defineRuntimeTool(
      NAMESPACE,
      "create_trigger",
      `Create an EVENT trigger: when something happens in the world, run a task and (optionally) boop the user. Use for "when/whenever X happens" requests — as opposed to create_automation, which is for "every [time]" schedules.

Two sources:
- composio: fires on a toolkit event. Requires toolkit + trigger_slug (get it from list_trigger_types first). The toolkit must be CONNECTED — check with list_integrations if unsure.
- location: fires when the user's phone reports arriving at / leaving a named place (requires the user to set up the location shortcut; see docs). Requires place + location_event.

Use "filter" for natural-language conditions ("only if the sender is my landlord", "only PRs that touch the server/ directory") — the sub-agent checks it against the event payload before acting and stays silent when unmet.

Integrations available for the task: ${integrationHint}`,
      {
        name: z.string().describe("Short label, e.g. 'landlord email alert'."),
        source: z.enum(["composio", "location"]),
        toolkit: z
          .string()
          .optional()
          .describe("composio source: toolkit slug the event comes from, e.g. 'gmail'."),
        trigger_slug: z
          .string()
          .optional()
          .describe("composio source: exact trigger type slug from list_trigger_types."),
        place: z
          .string()
          .optional()
          .describe("location source: named place, e.g. 'office', 'gym'."),
        location_event: z
          .enum(["arrived", "left"])
          .optional()
          .describe("location source: fire on arrival or departure. Default arrived."),
        filter: z
          .string()
          .optional()
          .describe("Natural-language condition the event must meet, checked before acting."),
        task: z
          .string()
          .describe("What the sub-agent should do when the event fires — specific, self-contained."),
        integrations: z
          .array(z.string())
          .optional()
          .default([])
          .describe("Integration names the sub-agent needs for the task. [] for notify-only triggers."),
        notify: z
          .boolean()
          .optional()
          .default(true)
          .describe("If true, send the result to this conversation when it fires."),
      },
      async (args) => {
        if (args.source === "composio") {
          if (!args.toolkit || !args.trigger_slug) {
            return runtimeText("composio triggers need both toolkit and trigger_slug.", false);
          }
          if (!getComposio()) {
            return runtimeText("Composio is not configured — event triggers need COMPOSIO_API_KEY.", false);
          }
          // Provision the Composio-side trigger instance on every active
          // connection of the toolkit; without this the webhook never fires.
          const connections = (await listConnectedToolkits()).filter(
            (c) => c.slug === args.toolkit!.toLowerCase() && c.status === "ACTIVE",
          );
          if (connections.length === 0) {
            return runtimeText(
              `No active "${args.toolkit}" connection. The user needs to connect it from the dashboard's Connections tab first.`,
              false,
            );
          }
          let provisioned = 0;
          for (const conn of connections) {
            const id = await ensureTrigger(args.trigger_slug.toUpperCase(), conn.connectionId);
            if (id) provisioned++;
          }
          if (provisioned === 0) {
            return runtimeText(
              `Could not register "${args.trigger_slug}" with Composio — double-check the slug via list_trigger_types.`,
              false,
            );
          }
        } else {
          if (!args.place) {
            return runtimeText("location triggers need a place name.", false);
          }
        }

        const triggerId = randomId("trig");
        await convex.mutation(api.triggers.create, {
          triggerId,
          name: args.name,
          task: args.task,
          integrations: args.integrations,
          source: args.source,
          toolkit: args.toolkit?.toLowerCase(),
          triggerSlug: args.trigger_slug?.toUpperCase(),
          place: args.place?.trim().toLowerCase(),
          locationEvent: args.source === "location" ? (args.location_event ?? "arrived") : undefined,
          filter: args.filter,
          conversationId,
          notifyConversationId: args.notify ? conversationId : undefined,
        });
        const what =
          args.source === "composio"
            ? `on ${args.trigger_slug} (${args.toolkit})`
            : `when the user ${args.location_event ?? "arrived"} → "${args.place}"`;
        return runtimeText(`Created trigger ${triggerId} "${args.name}" — fires ${what}.`);
      },
    ),

    defineRuntimeTool(
      NAMESPACE,
      "list_triggers",
      "List event triggers for this conversation.",
      { enabledOnly: z.boolean().optional().default(false) },
      async (args) => {
        const all = await convex.query(api.triggers.list, { enabledOnly: args.enabledOnly });
        const mine = all.filter((t) => t.conversationId === conversationId);
        if (mine.length === 0) return runtimeText("No event triggers.");
        const lines = mine.map((t) => {
          const on =
            t.source === "composio"
              ? `${t.triggerSlug} (${t.toolkit})`
              : `location ${t.locationEvent}:${t.place}`;
          return `• [${t.triggerId}] ${t.enabled ? "●" : "○"} "${t.name}" — on ${on}${t.filter ? ` — if: ${t.filter}` : ""} — ${t.task}`;
        });
        return runtimeText(lines.join("\n"));
      },
    ),

    defineRuntimeTool(
      NAMESPACE,
      "toggle_trigger",
      "Enable or disable an event trigger by id.",
      { triggerId: z.string(), enabled: z.boolean() },
      async (args) => {
        const id = await convex.mutation(api.triggers.setEnabled, args);
        return runtimeText(id ? `Set ${args.triggerId} enabled=${args.enabled}.` : "Not found.");
      },
    ),

    defineRuntimeTool(
      NAMESPACE,
      "delete_trigger",
      "Permanently remove an event trigger.",
      { triggerId: z.string() },
      async (args) => {
        const id = await convex.mutation(api.triggers.remove, args);
        return runtimeText(id ? `Deleted ${args.triggerId}.` : "Not found.");
      },
    ),
  ];
}
