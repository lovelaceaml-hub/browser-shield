import { loadSettings, saveSettings, exportSettingsAsJson, parseImportedSettingsJson } from "../settings/src/storage.js";
import { StorageSchema } from "../settings/src/schema.js";

document.addEventListener("DOMContentLoaded", async () => {
  const globalSelection = document.getElementById("globalSelection") as HTMLInputElement;
  const globalContextMenu = document.getElementById("globalContextMenu") as HTMLInputElement;
  const globalAutoplay = document.getElementById("globalAutoplay") as HTMLInputElement;
  const globalTracking = document.getElementById("globalTracking") as HTMLInputElement;
  const globalModifierLinks = document.getElementById("globalModifierLinks") as HTMLInputElement;
  const globalMediaSuite = document.getElementById("globalMediaSuite") as HTMLInputElement;

  const newDomainInput = document.getElementById("newDomainInput") as HTMLInputElement;
  const addDomainBtn = document.getElementById("addDomainBtn") as HTMLButtonElement;
  const rulesTableBody = document.getElementById("rulesTableBody") as HTMLElement;

  const codeDomainSelect = document.getElementById("codeDomainSelect") as HTMLSelectElement;
  const customCssInput = document.getElementById("customCssInput") as HTMLTextAreaElement;
  const customJsInput = document.getElementById("customJsInput") as HTMLTextAreaElement;
  const saveCodeBtn = document.getElementById("saveCodeBtn") as HTMLButtonElement;

  const redirectPatternInput = document.getElementById("redirectPatternInput") as HTMLInputElement;
  const redirectTargetInput = document.getElementById("redirectTargetInput") as HTMLInputElement;
  const addRedirectBtn = document.getElementById("addRedirectBtn") as HTMLButtonElement;
  const redirectsTableBody = document.getElementById("redirectsTableBody") as HTMLElement;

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
    globalMediaSuite.checked = settingsData.globalSettings.enableMediaSuite;
  }

  function renderRulesTable() {
    rulesTableBody.innerHTML = "";
    codeDomainSelect.innerHTML = `<option value="">-- Choose Domain --</option>`;

    const rules = Object.values(settingsData.domainRules);

    if (rules.length === 0) {
      rulesTableBody.innerHTML = `<tr><td colspan="3" style="color: var(--text-muted); text-align: center;">No domain exceptions configured.</td></tr>`;
      return;
    }

    rules.forEach((rule) => {
      // Populate select dropdown
      const opt = document.createElement("option");
      opt.value = rule.domain;
      opt.textContent = rule.domain;
      codeDomainSelect.appendChild(opt);

      // Populate rules table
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

  function renderRedirectsTable() {
    redirectsTableBody.innerHTML = "";
    const redirects = settingsData.redirectRules || [];

    if (redirects.length === 0) {
      redirectsTableBody.innerHTML = `<tr><td colspan="3" style="color: var(--text-muted); text-align: center;">No pattern redirects configured.</td></tr>`;
      return;
    }

    redirects.forEach((rule) => {
      const tr = document.createElement("tr");

      const patternTd = document.createElement("td");
      patternTd.textContent = rule.pattern;

      const targetTd = document.createElement("td");
      targetTd.textContent = rule.target;

      const actionsTd = document.createElement("td");
      const deleteBtn = document.createElement("button");
      deleteBtn.textContent = "Remove";
      deleteBtn.className = "btn btn-danger";
      deleteBtn.addEventListener("click", async () => {
        settingsData.redirectRules = settingsData.redirectRules.filter((r) => r.id !== rule.id);
        await saveSettings(settingsData);
        renderRedirectsTable();
      });

      actionsTd.appendChild(deleteBtn);
      tr.appendChild(patternTd);
      tr.appendChild(targetTd);
      tr.appendChild(actionsTd);

      redirectsTableBody.appendChild(tr);
    });
  }

  async function saveGlobalChanges() {
    settingsData.globalSettings = {
      ...settingsData.globalSettings,
      restoreSelection: globalSelection.checked,
      protectContextMenu: globalContextMenu.checked,
      stopAutoplay: globalAutoplay.checked,
      stripTrackingLinks: globalTracking.checked,
      protectModifierLinks: globalModifierLinks.checked,
      enableMediaSuite: globalMediaSuite.checked
    };
    await saveSettings(settingsData);
  }

  globalSelection.addEventListener("change", saveGlobalChanges);
  globalContextMenu.addEventListener("change", saveGlobalChanges);
  globalAutoplay.addEventListener("change", saveGlobalChanges);
  globalTracking.addEventListener("change", saveGlobalChanges);
  globalModifierLinks.addEventListener("change", saveGlobalChanges);
  globalMediaSuite.addEventListener("change", saveGlobalChanges);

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

  codeDomainSelect.addEventListener("change", () => {
    const selectedDomain = codeDomainSelect.value;
    if (selectedDomain && settingsData.domainRules[selectedDomain]) {
      const rule = settingsData.domainRules[selectedDomain];
      customCssInput.value = rule.customCss || "";
      customJsInput.value = rule.customJs || "";
    } else {
      customCssInput.value = "";
      customJsInput.value = "";
    }
  });

  saveCodeBtn.addEventListener("click", async () => {
    const selectedDomain = codeDomainSelect.value;
    if (!selectedDomain || !settingsData.domainRules[selectedDomain]) {
      alert("Please select a valid target domain first.");
      return;
    }

    settingsData.domainRules[selectedDomain].customCss = customCssInput.value;
    settingsData.domainRules[selectedDomain].customJs = customJsInput.value;

    await saveSettings(settingsData);
    alert(`Custom CSS & JS saved for ${selectedDomain}!`);
  });

  addRedirectBtn.addEventListener("click", async () => {
    const pattern = redirectPatternInput.value.trim().toLowerCase();
    const target = redirectTargetInput.value.trim().toLowerCase();

    if (!pattern || !target) return;

    settingsData.redirectRules = settingsData.redirectRules || [];
    settingsData.redirectRules.push({
      id: Date.now().toString(),
      pattern,
      target,
      enabled: true
    });

    await saveSettings(settingsData);
    redirectPatternInput.value = "";
    redirectTargetInput.value = "";
    renderRedirectsTable();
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
        renderRedirectsTable();
        alert("Settings imported successfully!");
      } catch (err) {
        alert("Error importing settings: " + (err as Error).message);
      }
    };
    reader.readAsText(file);
  });

  renderGlobalSettings();
  renderRulesTable();
  renderRedirectsTable();
});
