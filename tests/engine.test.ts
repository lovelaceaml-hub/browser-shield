import { describe, it, expect } from "vitest";
import { matchesDomainPattern, resolveEffectivePolicy } from "../packages/settings/src/matcher.js";
import { DEFAULT_STORAGE_DATA, StorageSchema } from "../packages/settings/src/schema.js";
import { cleanUrl } from "../packages/core/src/tracking.js";
import { unwrapExitUrl } from "../packages/core/src/redirect.js";
import { isYouTubeAdActive, handleYouTubeVideoPlayback } from "../packages/core/src/site-adapters/youtube.js";

describe("Domain Matcher & Settings Inheritance", () => {
  it("matches exact hostnames and wildcards correctly", () => {
    expect(matchesDomainPattern("example.com", "example.com")).toBe(true);
    expect(matchesDomainPattern("www.example.com", "example.com")).toBe(true);
    expect(matchesDomainPattern("sub.github.com", "*.github.com")).toBe(true);
    expect(matchesDomainPattern("github.com", "*.github.com")).toBe(true);
    expect(matchesDomainPattern("other.com", "example.com")).toBe(false);
  });

  it("resolves default global settings when no domain rule exists", () => {
    const policy = resolveEffectivePolicy("unknown.org", DEFAULT_STORAGE_DATA);
    expect(policy.extensionEnabled).toBe(true);
    expect(policy.settings.restoreSelection).toBe(true);
    expect(policy.settings.protectContextMenu).toBe(true);
    expect(policy.settings.enableMediaSuite).toBe(true);
  });

  it("applies domain overrides when configured", () => {
    const customSchema: StorageSchema = {
      ...DEFAULT_STORAGE_DATA,
      domainRules: {
        "docs.google.com": {
          domain: "docs.google.com",
          enabled: false,
          overrides: { restoreSelection: false }
        }
      }
    };

    const policy = resolveEffectivePolicy("docs.google.com", customSchema);
    expect(policy.extensionEnabled).toBe(false);
    expect(policy.settings.restoreSelection).toBe(false);
  });
});

describe("URL Tracking Parameters Stripper", () => {
  it("strips utm_* parameters cleanly", () => {
    const input = "https://example.com/page?utm_source=newsletter&utm_medium=email&id=123";
    const cleaned = cleanUrl(input);
    expect(cleaned).toBe("https://example.com/page?id=123");
  });

  it("strips fbclid and gclid parameters", () => {
    const input = "https://shop.com/product?fbclid=IwAR123&gclid=789xyz&item=shirt";
    const cleaned = cleanUrl(input);
    expect(cleaned).toBe("https://shop.com/product?item=shirt");
  });

  it("leaves clean URLs unchanged", () => {
    const input = "https://example.com/search?q=test";
    const cleaned = cleanUrl(input);
    expect(cleaned).toBe("https://example.com/search?q=test");
  });
});

describe("Pattern Redirect & Exit Link Unwrapper", () => {
  it("unwraps exit redirect URLs cleanly", () => {
    const exitUrl = "https://out.example.com/redirect?url=https%3A%2F%2Ftargetsite.com%2Fpath";
    const unwrapped = unwrapExitUrl(exitUrl);
    expect(unwrapped).toBe("https://targetsite.com/path");
  });

  it("returns original URL if no redirect query parameter is found", () => {
    const normalUrl = "https://example.com/regular-page";
    expect(unwrapExitUrl(normalUrl)).toBe(normalUrl);
  });
});

describe("YouTube Site Adapter Ad & Video Playback", () => {
  it("does not treat static .video-ads DOM container as active ad", () => {
    const mockDoc = {
      querySelector: (selector: string) => {
        if (selector === "#movie_player, .html5-video-player") {
          return { classList: { contains: () => false } };
        }
        if (selector === ".video-ads") {
          return {}; // Static container present on all YouTube pages
        }
        return null;
      }
    } as unknown as Document;

    expect(isYouTubeAdActive(mockDoc)).toBe(false);
  });

  it("detects active ad when .ad-showing class is present", () => {
    const mockDoc = {
      querySelector: (selector: string) => {
        if (selector === "#movie_player, .html5-video-player") {
          return { classList: { contains: (cls: string) => cls === "ad-showing" } };
        }
        return null;
      }
    } as unknown as Document;

    expect(isYouTubeAdActive(mockDoc)).toBe(true);
  });

  it("recovers normal video speed and audio if stuck at 16x speed", () => {
    const video = { playbackRate: 16.0, muted: true };
    const mockDoc = {
      querySelector: (selector: string) => {
        if (selector === ".html5-main-video") return video;
        if (selector === "#movie_player, .html5-video-player") {
          return { classList: { contains: () => false } };
        }
        return null;
      }
    } as unknown as Document;

    handleYouTubeVideoPlayback(mockDoc);

    expect(video.playbackRate).toBe(1.0);
    expect(video.muted).toBe(false);
  });

  it("restores normal video speed and audio after ad finishes", () => {
    const video = { playbackRate: 16.0, muted: true };
    const wasAdActiveRef = { current: true };
    const mockDoc = {
      querySelector: (selector: string) => {
        if (selector === ".html5-main-video") return video;
        if (selector === "#movie_player, .html5-video-player") {
          return { classList: { contains: () => false } };
        }
        return null;
      }
    } as unknown as Document;

    handleYouTubeVideoPlayback(mockDoc, wasAdActiveRef);

    expect(video.playbackRate).toBe(1.0);
    expect(video.muted).toBe(false);
    expect(wasAdActiveRef.current).toBe(false);
  });
});

