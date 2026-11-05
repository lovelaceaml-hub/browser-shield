import { describe, expect, it } from "vitest";
import { resolveRedirect } from "../packages/core/src/redirect.js";
import { resolveEffectivePolicy } from "../packages/settings/src/matcher.js";
import { DEFAULT_STORAGE_DATA } from "../packages/settings/src/schema.js";

const rule = { id: "r1", pattern: "reddit.com", target: "old.reddit.com", enabled: true };

describe("resolveRedirect", () => {
  it("redirects the matching host to the target host", () => {
    expect(resolveRedirect("https://www.reddit.com/r/test?x=1", [rule])).toBe("https://old.reddit.com/r/test?x=1");
  });

  it("covers subdomains of a plain pattern and tolerates a trailing slash in the target", () => {
    expect(resolveRedirect("https://m.reddit.com/r/test", [rule])).toBe("https://old.reddit.com/r/test");
    expect(resolveRedirect("https://reddit.com/", [{ ...rule, target: "old.reddit.com/" }])).toBe("https://old.reddit.com/");
  });

  it("does not loop once already on the target", () => {
    expect(resolveRedirect("https://old.reddit.com/r/test", [rule])).toBeNull();
  });

  it("ignores empty patterns, disabled rules and look-alike hosts", () => {
    expect(resolveRedirect("https://example.com/", [{ ...rule, pattern: "" }])).toBeNull();
    expect(resolveRedirect("https://reddit.com/", [{ ...rule, enabled: false }])).toBeNull();
    expect(resolveRedirect("https://notreddit.com/", [rule])).toBeNull();
  });
});

describe("preset inheritance", () => {
  it("keeps global settings that a preset does not list", () => {
    const storage = structuredClone(DEFAULT_STORAGE_DATA);
    storage.presets.partial = { id: "partial", name: "Partial", settings: { stopAutoplay: false } as any };
    storage.domainRules["example.com"] = { domain: "example.com", enabled: true, presetId: "partial" } as any;
    const policy = resolveEffectivePolicy("example.com", storage);
    expect(policy.settings.stopAutoplay).toBe(false);
    expect(policy.settings.restoreSelection).toBe(true);
    expect(policy.settings.enableRedirects).toBe(true);
  });
});
