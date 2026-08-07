import { loadSettings, saveSettings } from "../settings/src/storage.js";
import { resolveEffectivePolicy } from "../settings/src/matcher.js";

document.addEventListener("DOMContentLoaded", async () => {
  const currentDomainEl = document.getElementById("currentDomain") as HTMLElement;
  const statusBadge = document.getElementById("statusBadge") as HTMLElement;
  const masterToggle = document.getElementById("masterToggle") as HTMLInputElement;

  const toggleSelection = document.getElementById("toggleSelection") as HTMLInputElement;
  const toggleContextMenu = document.getElementById("toggleContextMenu") as HTMLInputElement;
  const toggleAutoplay = document.getElementById("toggleAutoplay") as HTMLInputElement;
  const toggleTracking = document.getElementById("toggleTracking") as HTMLInputElement;
  const toggleModifierLinks = document.getElementById("toggleModifierLinks") as HTMLInputElement;

  const openOptionsBtn = document.getElementById("openOptionsBtn") as HTMLButtonElement;

  // Query active tab URL
  let activeHostname = "example.com";
  if (typeof chrome !== "undefined" && chrome.tabs && chrome.tabs.query) {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab && tab.url) {
      try {
        const u = new URL(tab.url);
        activeHostname = u.hostname || "example.com";
      } catch {
        activeHostname = "example.com";
      }
    }
  }

  currentDomainEl.textContent = activeHostname;

  const settingsData = await loadSettings();
  const policy = resolveEffectivePolicy(activeHostname, settingsData);

  masterToggle.checked = policy.extensionEnabled;
  updateStatusBadge(policy.extensionEnabled);

  toggleSelection.checked = policy.settings.restoreSelection;
  toggleContextMenu.checked = policy.settings.protectContextMenu;
  toggleAutoplay.checked = policy.settings.stopAutoplay;
  toggleTracking.checked = policy.settings.stripTrackingLinks;
  toggleModifierLinks.checked = policy.settings.protectModifierLinks;

  function updateStatusBadge(enabled: boolean) {
    if (enabled) {
      statusBadge.textContent = "Active";
      statusBadge.classList.remove("disabled");
    } else {
      statusBadge.textContent = "Paused";
      statusBadge.classList.add("disabled");
    }
  }

  async function updateSettings() {
    const enabled = masterToggle.checked;
    updateStatusBadge(enabled);

    const existingRule = settingsData.domainRules[activeHostname] || {
      domain: activeHostname,
      enabled: true,
      overrides: {}
    };

    existingRule.enabled = enabled;
    existingRule.overrides = {
      restoreSelection: toggleSelection.checked,
      protectContextMenu: toggleContextMenu.checked,
      stopAutoplay: toggleAutoplay.checked,
      stripTrackingLinks: toggleTracking.checked,
      protectModifierLinks: toggleModifierLinks.checked
    };

    settingsData.domainRules[activeHostname] = existingRule;
    await saveSettings(settingsData);
  }

  masterToggle.addEventListener("change", updateSettings);
  toggleSelection.addEventListener("change", updateSettings);
  toggleContextMenu.addEventListener("change", updateSettings);
  toggleAutoplay.addEventListener("change", updateSettings);
  toggleTracking.addEventListener("change", updateSettings);
  toggleModifierLinks.addEventListener("change", updateSettings);

  openOptionsBtn.addEventListener("click", () => {
    if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.openOptionsPage) {
      chrome.runtime.openOptionsPage();
    } else {
      window.open("options.html", "_blank");
    }
  });
});
