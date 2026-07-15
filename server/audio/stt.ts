// Voice-note transcription via a Voxtral-compatible speech-to-text endpoint.
//
// The agent runtimes (Claude Agent SDK / Codex app-server) don't accept
// audio, and subscription auth doesn't include a transcription API — so STT
// is its own small client, pointed at any OpenAI-compatible
// `/audio/transcriptions` endpoint. Defaults target Mistral's hosted Voxtral;
// self-hosted fronts (vLLM etc.) work by overriding VOXTRAL_BASE_URL.
//
// Env:
//   VOXTRAL_API_KEY   — bearer key. Required for hosted Mistral; optional for
//                       self-hosted endpoints that don't check auth.
//   VOXTRAL_BASE_URL  — default https://api.mistral.ai/v1
//   VOXTRAL_MODEL     — default voxtral-mini-latest
// STT is enabled when either VOXTRAL_API_KEY or VOXTRAL_BASE_URL is set.
import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

export const MAX_AUDIO_BYTES = 25 * 1024 * 1024; // 25 MB

const DEFAULT_BASE_URL = "https://api.mistral.ai/v1";
const DEFAULT_MODEL = "voxtral-mini-latest";

// Formats the endpoint accepts directly. iMessage voice memos arrive as
// .caf (Core Audio Format) or .amr, which hosted STT endpoints generally
// reject — those get transcoded through ffmpeg when it's on PATH.
const DIRECT_EXTENSIONS = new Set(["mp3", "m4a", "wav", "ogg", "opus", "flac", "aac", "webm", "mp4"]);
const TRANSCODE_EXTENSIONS = new Set(["caf", "amr", "3gp", "aiff", "aif"]);

export interface SttConfig {
  baseUrl: string;
  apiKey?: string;
  model: string;
}

export function getSttConfig(env: NodeJS.ProcessEnv = process.env): SttConfig | null {
  const apiKey = env.VOXTRAL_API_KEY?.trim() || undefined;
  const baseUrl = env.VOXTRAL_BASE_URL?.trim() || undefined;
  if (!apiKey && !baseUrl) return null;
  return {
    baseUrl: (baseUrl ?? DEFAULT_BASE_URL).replace(/\/$/, ""),
    apiKey,
    model: env.VOXTRAL_MODEL?.trim() || DEFAULT_MODEL,
  };
}

function extensionOf(value: string): string {
  const clean = value.split(/[?#]/)[0] ?? "";
  const dot = clean.lastIndexOf(".");
  return dot >= 0 ? clean.slice(dot + 1).toLowerCase() : "";
}

// Sendblue CDN responses frequently ship audio as application/octet-stream,
// so the URL extension is checked alongside the content-type.
export function looksLikeAudio(contentType: string | undefined, url: string): boolean {
  const mime = (contentType ?? "").split(";")[0]!.trim().toLowerCase();
  if (mime.startsWith("audio/")) return true;
  const ext = extensionOf(url);
  return DIRECT_EXTENSIONS.has(ext) || TRANSCODE_EXTENSIONS.has(ext);
}

let ffmpegAvailable: boolean | null = null;
async function hasFfmpeg(): Promise<boolean> {
  if (ffmpegAvailable !== null) return ffmpegAvailable;
  try {
    await execFileAsync("ffmpeg", ["-version"], { timeout: 5_000 });
    ffmpegAvailable = true;
  } catch {
    ffmpegAvailable = false;
  }
  return ffmpegAvailable;
}

async function transcodeToMp3(input: Buffer, ext: string): Promise<Buffer> {
  const dir = await mkdtemp(join(tmpdir(), "boop-stt-"));
  const inPath = join(dir, `in.${ext || "caf"}`);
  const outPath = join(dir, "out.mp3");
  try {
    await writeFile(inPath, input);
    await execFileAsync(
      "ffmpeg",
      ["-y", "-i", inPath, "-ar", "16000", "-ac", "1", "-b:a", "48k", outPath],
      { timeout: 60_000 },
    );
    return await readFile(outPath);
  } finally {
    await rm(dir, { recursive: true, force: true }).catch(() => undefined);
  }
}

export type TranscribeResult =
  | { ok: true; text: string }
  | { ok: false; reason: string };

export async function transcribeAudio(
  audio: Buffer,
  sourceUrl: string,
  contentType: string | undefined,
  config: SttConfig | null = getSttConfig(),
): Promise<TranscribeResult> {
  if (!config) {
    return {
      ok: false,
      reason: "voice transcription is not configured (set VOXTRAL_API_KEY or VOXTRAL_BASE_URL)",
    };
  }
  if (audio.byteLength > MAX_AUDIO_BYTES) {
    return { ok: false, reason: `audio too large: >${MAX_AUDIO_BYTES} bytes` };
  }

  const ext = extensionOf(sourceUrl);
  let body = audio;
  let filename = `voice-note.${ext || "m4a"}`;
  if (TRANSCODE_EXTENSIONS.has(ext)) {
    if (await hasFfmpeg()) {
      try {
        body = await transcodeToMp3(audio, ext);
        filename = "voice-note.mp3";
      } catch (err) {
        return { ok: false, reason: `ffmpeg transcode failed: ${String(err)}` };
      }
    } else {
      // No ffmpeg — send as-is and let the endpoint try. Some fronts accept
      // more formats than the documented set.
      console.warn(`[stt] .${ext} audio without ffmpeg on PATH — sending untranscoded`);
    }
  }

  const form = new FormData();
  const mime = filename.endsWith(".mp3") ? "audio/mpeg" : (contentType ?? "application/octet-stream");
  form.append("file", new Blob([new Uint8Array(body)], { type: mime }), filename);
  form.append("model", config.model);

  let res: Response;
  try {
    res = await fetch(`${config.baseUrl}/audio/transcriptions`, {
      method: "POST",
      headers: config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : undefined,
      body: form,
      signal: AbortSignal.timeout(120_000),
    });
  } catch (err) {
    return { ok: false, reason: `transcription request failed: ${String(err)}` };
  }
  if (!res.ok) {
    const detail = (await res.text().catch(() => "")).slice(0, 300);
    return { ok: false, reason: `transcription failed: HTTP ${res.status} ${detail}` };
  }
  try {
    const parsed = (await res.json()) as { text?: unknown };
    const text = typeof parsed.text === "string" ? parsed.text.trim() : "";
    if (!text) return { ok: false, reason: "transcription returned no text" };
    return { ok: true, text };
  } catch (err) {
    return { ok: false, reason: `transcription response unreadable: ${String(err)}` };
  }
}
