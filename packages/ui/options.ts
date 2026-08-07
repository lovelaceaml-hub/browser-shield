import { loadSettings, saveSettings, exportSettingsAsJson, parseImportedSettingsJson } from "../settings/src/storage.js";
import { StorageSchema } from "../settings/src/schema.js";

document.addEventListener("DOMContentLoaded", async () => {
  const globalSelection = document.getElementById("globalSelection") as HTMLInputElement;
  const globalContextMenu = document.getElementById("globalContextMenu") as HTMLInputElement;
  const globalAutoplay = document.getElementById("globalAutoplay") as HTMLInputElement;
  const globalTracking = document.getElementById("globalTracking") as HTMLInputElement;
  const globalModifierLinks = document.getElementById("globalModifierLinks") as HTMLInputElement;

  const newDomainInput = document.getElementById("newDomainInput") as HTMLInputElement;
  const addDomainBtn = document.getElementById("addDomainBtn") as HTMLButtonElement;
  const rulesTableBody = document.getElementById("rulesTableBody") as HTMLElement;

  const exportJsonBtn = document.getElementById("exportJsonBtn") as HTMLButtonElement;
  const triggerImportBtn = document.getElementById("triggerImportBtn") as HTMLButtonElement;
  const importJsonInput = document.getElementById("importJsonInput") as HTMLInputElement;

  let settingsData: StorageSchema = await loadSettings();

  function renderGlobalSettings() {
    globalSelection.checked = settingsData.globalSettings.restoreSelection;
    globalContextMenu.checked = settingsData.globalSettings.protectContextMenu;
    globalAutoplay.checked = settingsData.globalSettings.stopAutoplay;
    globalTracking.checked = settingsData.globalSettings.stripTrackingLinks;
    globalModifierLinks.checked = settingsData.globalSettings.protectModifierLinks;
  }

  function renderRulesTable() {
    rulesTableBody.innerHTML = "";
    const rules = Object.values(settingsData.domainRules);

    if (rules.length === 0) {
      rulesTableBody.innerHTML = `<tr><td colspan="3" style="color: var(--text-muted); text-align: center;">No domain exceptions configured.</td></tr>`;
      return;
    }

    rules.forEach((rule) => {
      const tr = document.createElement("tr");

      const domainTd = document.createElement("td");
      domainTd.textContent = rule.domain;

      const statusTd = document.createElement("td");
      statusTd.textContent = rule.enabled ? "Active" : "Paused";

      const actionsTd = document.createElement("td");
      const deleteBtn = document.createElement("button");
      deleteBtn.textContent = "Remove";
      deleteBtn.className = "btn btn-danger";
      deleteBtn.addEventListener("click", async () => {
        delete settingsData.domainRules[rule.domain];
        await saveSettings(settingsData);
        renderRulesTable();
      });

      actionsTd.appendChild(deleteBtn);
      tr.appendChild(domainTd);
      tr.appendChild(statusTd);
      tr.appendChild(actionsTd);

      rulesTableBody.appendChild(tr);
    });
  }

  async function saveGlobalChanges() {
    settingsData.globalSettings = {
      restoreSelection: globalSelection.checked,
      protectContextMenu: globalContextMenu.checked,
      stopAutoplay: globalAutoplay.checked,
      stripTrackingLinks: globalTracking.checked,
      protectModifierLinks: globalModifierLinks.checked
    };
    await saveSettings(settingsData);
  }

  globalSelection.addEventListener("change", saveGlobalChanges);
  globalContextMenu.addEventListener("change", saveGlobalChanges);
  globalAutoplay.addEventListener("change", saveGlobalChanges);
  globalTracking.addEventListener("change", saveGlobalChanges);
  globalModifierLinks.addEventListener("change", saveGlobalChanges);

  addDomainBtn.addEventListener("click", async () => {
    const domain = newDomainInput.value.trim().toLowerCase();
    if (!domain) return;

    settingsData.domainRules[domain] = {
      domain,
      enabled: true,
      overrides: {}
    };

    await saveSettings(settingsData);
    newDomainInput.value = "";
    renderRulesTable();
  });

  exportJsonBtn.addEventListener("click", () => {
    const jsonStr = exportSettingsAsJson(settingsData);
    const blob = new Blob([jsonStr], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "browser-shield-settings.json";
    a.click();
    URL.revokeObjectURL(url);
  });

  triggerImportBtn.addEventListener("click", () => {
    importJsonInput.click();
  });

  importJsonInput.addEventListener("change", (e) => {
    const file = (e.target as HTMLInputElement).files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = async (event) => {
      try {
        const text = event.target?.result as string;
        settingsData = parseImportedSettingsJson(text);
        await saveSettings(settingsData);
        renderGlobalSettings();
        renderRulesTable();
        alert("Settings imported successfully!");
      } catch (err) {
        alert("Error importing settings: " + (err as Error).message);
      }
    };
    reader.readAsText(file);
  });

  renderGlobalSettings();
  renderRulesTable();
});
