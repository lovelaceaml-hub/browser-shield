import { loadSettings } from "../../settings/src/storage.js";
import { resolveEffectivePolicy } from "../../settings/src/matcher.js";
import { enableSelectionProtection } from "./selection.js";
import { enableContextMenuProtection } from "./contextmenu.js";
import { enableAutoplayProtection } from "./autoplay.js";
import { enableTrackingProtection } from "./tracking.js";
import { enableModifierLinkProtection } from "./modifier-links.js";
import { enableMediaSuite } from "./media.js";
import { applyHiddenSelectors } from "./inspector.js";
import { injectCustomCss, executeCustomJs } from "./snippets.js";
import { enableRedirectEngine } from "./redirect.js";
import { enableYouTubeAdapter } from "./site-adapters/youtube.js";
import { enableInstagramAdapter } from "./site-adapters/instagram.js";
import { enableRedditAdapter } from "./site-adapters/reddit.js";
import { enablePrivacySuite } from "./privacy.js";

export async function bootstrapEngine(): Promise<void> {
  const currentHost = window.location.hostname;
  if (!currentHost) return;

  const storage = await loadSettings();
  const policy = resolveEffectivePolicy(currentHost, storage);

  // Evaluate global redirects first
  if (storage.redirectRules && storage.redirectRules.length > 0) {
    enableRedirectEngine(storage.redirectRules);
  }

  // Boot privacy defenses globally
  enablePrivacySuite();

  // Boot site-specific adapters
  if (currentHost.includes("youtube.com")) enableYouTubeAdapter();
  if (currentHost.includes("instagram.com")) enableInstagramAdapter();
  if (currentHost.includes("reddit.com")) enableRedditAdapter();

  // If extension is disabled for this domain, exit early
  if (!policy.extensionEnabled) {
    console.log(`[Browser Shield] Disabled on ${policy.domain}`);
    return;
  }

  console.log(`[Browser Shield] Active policy on ${policy.domain}:`, policy.settings);

  // Core V1 Protections
  if (policy.settings.restoreSelection) enableSelectionProtection();
  if (policy.settings.protectContextMenu) enableContextMenuProtection();
  if (policy.settings.stopAutoplay) enableAutoplayProtection();
  if (policy.settings.stripTrackingLinks) enableTrackingProtection();
  if (policy.settings.protectModifierLinks) enableModifierLinkProtection();

  // Phase 2 Expansion Modules
  if (policy.settings.enableMediaSuite) enableMediaSuite();

  // Load domain rule specific extras
  const matchedRule = storage.domainRules[currentHost];
  if (matchedRule) {
    if (policy.settings.enableElementHiding && matchedRule.hiddenSelectors) {
      applyHiddenSelectors(matchedRule.hiddenSelectors);
    }
    if (policy.settings.enableCustomCode) {
      if (matchedRule.customCss) injectCustomCss(matchedRule.customCss);
      if (matchedRule.customJs) executeCustomJs(matchedRule.customJs);
    }
  }
}
