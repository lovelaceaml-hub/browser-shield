import { DomainRule, FeatureSettings, StorageSchema } from "./schema.js";

/**
 * Normalizes hostname for matching (e.g. "www.github.com" -> "github.com")
 */
export function normalizeHostname(hostname: string): string {
  let h = hostname.toLowerCase().trim();
  if (h.startsWith("www.")) {
    h = h.slice(4);
  }
  return h;
}

/**
 * Checks if a given hostname matches a domain pattern.
 * Supports exact matches ("github.com") and wildcard subdomains ("*.github.com").
 */
export function matchesDomainPattern(hostname: string, pattern: string): boolean {
  const normHost = normalizeHostname(hostname);
  const normPat = normalizeHostname(pattern);

  if (normHost === normPat) return true;

  if (normPat.startsWith("*.")) {
    const baseDomain = normPat.slice(2);
    return normHost === baseDomain || normHost.endsWith("." + baseDomain);
  }

  return false;
}

export interface EffectiveDomainPolicy {
  domain: string;
  extensionEnabled: boolean;
  settings: FeatureSettings;
}

/**
 * Resolves effective settings for a target hostname using the 3-tier hierarchy:
 * Global Defaults -> Preset -> Domain Overrides
 */
export function resolveEffectivePolicy(
  hostname: string,
  schema: StorageSchema
): EffectiveDomainPolicy {
  const normHost = normalizeHostname(hostname);
  
  // Find matching domain rule (exact or wildcard)
  let matchedRule: DomainRule | undefined;
  for (const ruleKey of Object.keys(schema.domainRules)) {
    const rule = schema.domainRules[ruleKey];
    if (matchesDomainPattern(normHost, rule.domain)) {
      matchedRule = rule;
      break;
    }
  }

  // Base settings start at global settings
  let effectiveSettings: FeatureSettings = { ...schema.globalSettings };

  if (matchedRule) {
    // If a preset is assigned, merge preset settings
    if (matchedRule.presetId && schema.presets[matchedRule.presetId]) {
      effectiveSettings = { ...effectiveSettings, ...schema.presets[matchedRule.presetId].settings };
    }

    // Merge specific domain overrides if present
    if (matchedRule.overrides) {
      effectiveSettings = { ...effectiveSettings, ...matchedRule.overrides };
    }

    return {
      domain: normHost,
      extensionEnabled: matchedRule.enabled,
      settings: effectiveSettings
    };
  }

  return {
    domain: normHost,
    extensionEnabled: true,
    settings: effectiveSettings
  };
}
