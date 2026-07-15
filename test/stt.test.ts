import { describe, expect, it } from "vitest";
import { getSttConfig, looksLikeAudio, transcribeAudio } from "../server/audio/stt.js";

describe("STT config", () => {
  it("is disabled when neither key nor base URL is set", () => {
    expect(getSttConfig({} as NodeJS.ProcessEnv)).toBeNull();
  });

  it("defaults to hosted Mistral Voxtral when only a key is set", () => {
    const cfg = getSttConfig({ VOXTRAL_API_KEY: "k" } as NodeJS.ProcessEnv);
    expect(cfg).toEqual({
      baseUrl: "https://api.mistral.ai/v1",
      apiKey: "k",
      model: "voxtral-mini-latest",
    });
  });

  it("supports keyless self-hosted endpoints via base URL alone", () => {
    const cfg = getSttConfig({
      VOXTRAL_BASE_URL: "http://localhost:8000/v1/",
      VOXTRAL_MODEL: "voxtral-small",
    } as NodeJS.ProcessEnv);
    expect(cfg).toEqual({
      baseUrl: "http://localhost:8000/v1",
      apiKey: undefined,
      model: "voxtral-small",
    });
  });

  it("reports a friendly reason when transcribing unconfigured", async () => {
    const result = await transcribeAudio(Buffer.from("x"), "https://cdn/x.m4a", "audio/mp4", null);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.reason).toContain("not configured");
  });
});

describe("audio detection", () => {
  it("detects audio content types", () => {
    expect(looksLikeAudio("audio/mp4", "https://cdn/x")).toBe(true);
    expect(looksLikeAudio("audio/x-caf; charset=binary", "https://cdn/x")).toBe(true);
  });

  it("falls back to the URL extension for octet-stream CDNs", () => {
    expect(looksLikeAudio("application/octet-stream", "https://cdn/voice.caf?sig=1")).toBe(true);
    expect(looksLikeAudio(undefined, "https://cdn/voice.m4a")).toBe(true);
    expect(looksLikeAudio(undefined, "https://cdn/voice.MP3")).toBe(true);
  });

  it("does not misclassify images or unknown attachments", () => {
    expect(looksLikeAudio("image/jpeg", "https://cdn/photo.jpg")).toBe(false);
    expect(looksLikeAudio("application/pdf", "https://cdn/doc.pdf")).toBe(false);
    expect(looksLikeAudio("application/octet-stream", "https://cdn/blob")).toBe(false);
  });
});
