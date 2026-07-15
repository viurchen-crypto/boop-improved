import { mutation, query } from "./_generated/server";
import { v } from "convex/values";

export const create = mutation({
  args: {
    triggerId: v.string(),
    name: v.string(),
    task: v.string(),
    integrations: v.array(v.string()),
    source: v.union(v.literal("composio"), v.literal("location")),
    toolkit: v.optional(v.string()),
    triggerSlug: v.optional(v.string()),
    place: v.optional(v.string()),
    locationEvent: v.optional(v.union(v.literal("arrived"), v.literal("left"))),
    filter: v.optional(v.string()),
    conversationId: v.optional(v.string()),
    notifyConversationId: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    const existing = await ctx.db
      .query("triggers")
      .withIndex("by_trigger_id", (q) => q.eq("triggerId", args.triggerId))
      .unique();
    if (existing) return existing._id;
    return await ctx.db.insert("triggers", {
      ...args,
      enabled: true,
      createdAt: Date.now(),
    });
  },
});

export const list = query({
  args: {
    enabledOnly: v.optional(v.boolean()),
    source: v.optional(v.union(v.literal("composio"), v.literal("location"))),
  },
  handler: async (ctx, args) => {
    const rows = args.enabledOnly
      ? await ctx.db
          .query("triggers")
          .withIndex("by_enabled", (q) => q.eq("enabled", true))
          .order("desc")
          .take(200)
      : await ctx.db.query("triggers").order("desc").take(200);
    return args.source ? rows.filter((t) => t.source === args.source) : rows;
  },
});

export const get = query({
  args: { triggerId: v.string() },
  handler: async (ctx, args) => {
    return await ctx.db
      .query("triggers")
      .withIndex("by_trigger_id", (q) => q.eq("triggerId", args.triggerId))
      .unique();
  },
});

export const setEnabled = mutation({
  args: { triggerId: v.string(), enabled: v.boolean() },
  handler: async (ctx, args) => {
    const row = await ctx.db
      .query("triggers")
      .withIndex("by_trigger_id", (q) => q.eq("triggerId", args.triggerId))
      .unique();
    if (!row) return null;
    await ctx.db.patch(row._id, { enabled: args.enabled });
    return row._id;
  },
});

export const remove = mutation({
  args: { triggerId: v.string() },
  handler: async (ctx, args) => {
    const row = await ctx.db
      .query("triggers")
      .withIndex("by_trigger_id", (q) => q.eq("triggerId", args.triggerId))
      .unique();
    if (!row) return null;
    await ctx.db.delete(row._id);
    return row._id;
  },
});

export const markFired = mutation({
  args: { triggerId: v.string(), lastFiredAt: v.number() },
  handler: async (ctx, args) => {
    const row = await ctx.db
      .query("triggers")
      .withIndex("by_trigger_id", (q) => q.eq("triggerId", args.triggerId))
      .unique();
    if (!row) return null;
    await ctx.db.patch(row._id, { lastFiredAt: args.lastFiredAt });
    return row._id;
  },
});

export const createRun = mutation({
  args: {
    runId: v.string(),
    triggerId: v.string(),
    event: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    return await ctx.db.insert("triggerRuns", {
      ...args,
      status: "running",
      startedAt: Date.now(),
    });
  },
});

export const updateRun = mutation({
  args: {
    runId: v.string(),
    status: v.union(
      v.literal("completed"),
      v.literal("skipped"),
      v.literal("failed"),
    ),
    result: v.optional(v.string()),
    error: v.optional(v.string()),
    agentId: v.optional(v.string()),
  },
  handler: async (ctx, args) => {
    const row = await ctx.db
      .query("triggerRuns")
      .withIndex("by_run_id", (q) => q.eq("runId", args.runId))
      .unique();
    if (!row) return null;
    await ctx.db.patch(row._id, {
      status: args.status,
      result: args.result,
      error: args.error,
      agentId: args.agentId,
      completedAt: Date.now(),
    });
    return row._id;
  },
});

export const recentRuns = query({
  args: { sinceMs: v.number(), limit: v.optional(v.number()) },
  handler: async (ctx, args) => {
    const rows = await ctx.db.query("triggerRuns").order("desc").take(args.limit ?? 50);
    return rows.filter((r) => r.startedAt >= args.sinceMs);
  },
});
