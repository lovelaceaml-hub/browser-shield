import { loadSettings, saveSettings } from "../settings/src/storage.js";
import { resolveEffectivePolicy } from "../settings/src/matcher.js";
import { capturePageContent, downloadCapturedArticleAsText } from "../core/src/tools/capture.js";
import { triggerVideoTranscription } from "../core/src/tools/transcribe.js";

document.addEventListener("DOMContentLoaded", async () => {
  const currentDomainEl = document.getElementById("currentDomain") as HTMLElement;
  const statusBadge = document.getElementById("statusBadge") as HTMLElement;
  const masterToggle = document.getElementById("masterToggle") as HTMLInputElement;

  const toggleSelection = document.getElementById("toggleSelection") as HTMLInputElement;
  const toggleContextMenu = document.getElementById("toggleContextMenu") as HTMLInputElement;
  const toggleAutoplay = document.getElementById("toggleAutoplay") as HTMLInputElement;
  const toggleTracking = document.getElementById("toggleTracking") as HTMLInputElement;
  const toggleModifierLinks = document.getElementById("toggleModifierLinks") as HTMLInputElement;
  const toggleMediaSuite = document.getElementById("toggleMediaSuite") as HTMLInputElement;

  const crawlSiteBtn = document.getElementById("crawlSiteBtn") as HTMLButtonElement;
  const captureArticleBtn = document.getElementById("captureArticleBtn") as HTMLButtonElement;
  const transcribeVideoBtn = document.getElementById("transcribeVideoBtn") as HTMLButtonElement;
  const inspectElementBtn = document.getElementById("inspectElementBtn") as HTMLButtonElement;
  const openOptionsBtn = document.getElementById("openOptionsBtn") as HTMLButtonElement;

  crawlSiteBtn.addEventListener("click", async () => {
    crawlSiteBtn.textContent = "Starting Crawl...";
    try {
      const activeUrl = activeHostname !== "example.com" ? (await chrome.tabs.query({ active: true, currentWindow: true }))[0]?.url : window.location.href;
      const res = await fetch("http://127.0.0.1:8765/crawl", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: activeUrl || `https://${activeHostname}`, mode: "category", depth: 2 })
      });
      if (res.ok) {
        alert(`Category crawl initiated for ${activeHostname}! Open Options -> Crawler Queue Manager to track progress.`);
      } else {
        alert("Local helper returned an error. Ensure Mac Helper Daemon is running on 127.0.0.1:8765.");
      }
    } catch {
      alert("Could not reach Mac Helper Daemon at 127.0.0.1:8765. Make sure daemon is running.");
    } finally {
      crawlSiteBtn.textContent = "Crawl Site / Category";
    }
  });

  // Query active tab URL
  let activeHostname = "example.com";
  let activeTabId: number | undefined;

  if (typeof chrome !== "undefined" && chrome.tabs && chrome.tabs.query) {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab && tab.url) {
      activeTabId = tab.id;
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
  toggleMediaSuite.checked = policy.settings.enableMediaSuite;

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
      protectModifierLinks: toggleModifierLinks.checked,
      enableMediaSuite: toggleMediaSuite.checked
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
  toggleMediaSuite.addEventListener("change", updateSettings);

  captureArticleBtn.addEventListener("click", () => {
    const article = capturePageContent();
    downloadCapturedArticleAsText(article);
  });

  transcribeVideoBtn.addEventListener("click", async () => {
    transcribeVideoBtn.textContent = "Requesting Transcript...";
    const res = await triggerVideoTranscription();
    alert(res.message);
    transcribeVideoBtn.textContent = "Transcribe Video to Word";
  });

  inspectElementBtn.addEventListener("click", () => {
    if (typeof chrome !== "undefined" && chrome.scripting && activeTabId) {
      chrome.scripting.executeScript({
        target: { tabId: activeTabId },
        func: () => {
          window.postMessage({ type: "BROWSER_SHIELD_START_INSPECTOR" }, "*");
        }
      });
      window.close();
    } else {
      alert("Element inspector active on page!");
    }
  });

  openOptionsBtn.addEventListener("click", () => {
    if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.openOptionsPage) {
      chrome.runtime.openOptionsPage();
    } else {
      window.open("options.html", "_blank");
    }
  });
});
