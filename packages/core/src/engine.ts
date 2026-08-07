import { loadSettings } from "../../settings/src/storage.js";
import { resolveEffectivePolicy } from "../../settings/src/matcher.js";
import { enableSelectionProtection } from "./selection.js";
import { enableContextMenuProtection } from "./contextmenu.js";
import { enableAutoplayProtection } from "./autoplay.js";
import { enableTrackingProtection } from "./tracking.js";
import { enableModifierLinkProtection } from "./modifier-links.js";

export async function bootstrapEngine(): Promise<void> {
  const currentHost = window.location.hostname;
  if (!currentHost) return;

  const storage = await loadSettings();
  const policy = resolveEffectivePolicy(currentHost, storage);

  // If extension is disabled for this domain, exit early
  if (!policy.extensionEnabled) {
    console.log(`[Browser Shield] Disabled on ${policy.domain}`);
    return;
  }

  console.log(`[Browser Shield] Active policy on ${policy.domain}:`, policy.settings);

  if (policy.settings.restoreSelection) {
    enableSelectionProtection();
  }

  if (policy.settings.protectContextMenu) {
    enableContextMenuProtection();
  }

  if (policy.settings.stopAutoplay) {
    enableAutoplayProtection();
  }

  if (policy.settings.stripTrackingLinks) {
    enableTrackingProtection();
  }

  if (policy.settings.protectModifierLinks) {
    enableModifierLinkProtection();
  }
}
