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

  // Crawler Elements
  const crawlUrlInput = document.getElementById("crawlUrlInput") as HTMLInputElement;
  const crawlModeSelect = document.getElementById("crawlModeSelect") as HTMLSelectElement;
  const crawlDepthInput = document.getElementById("crawlDepthInput") as HTMLInputElement;
  const startCrawlBtn = document.getElementById("startCrawlBtn") as HTMLButtonElement;
  const compileHandbookBtn = document.getElementById("compileHandbookBtn") as HTMLButtonElement;
  const crawlerTableBody = document.getElementById("crawlerTableBody") as HTMLElement;

  // Transcriber Elements
  const transcribeUrlInput = document.getElementById("transcribeUrlInput") as HTMLInputElement;
  const startTranscribeBtn = document.getElementById("startTranscribeBtn") as HTMLButtonElement;
  const transcriberTableBody = document.getElementById("transcriberTableBody") as HTMLElement;

  // Adapter Elements
  const adapterDomainInput = document.getElementById("adapterDomainInput") as HTMLInputElement;
  const adapterSelectorInput = document.getElementById("adapterSelectorInput") as HTMLInputElement;
  const addAdapterBtn = document.getElementById("addAdapterBtn") as HTMLButtonElement;
  const adaptersTableBody = document.getElementById("adaptersTableBody") as HTMLElement;

  async function fetchDaemonJobs(type: string): Promise<any[]> {
    try {
      const res = await fetch(`http://127.0.0.1:8765/jobs?type=${type}`);
      if (res.ok) {
        const data = await res.json();
        return data.jobs || [];
      }
    } catch {}
    return [];
  }

  async function renderCrawlerTable() {
    crawlerTableBody.innerHTML = "";
    const daemonJobs = await fetchDaemonJobs("crawl");
    const localJobs = settingsData.crawlJobs || [];

    const allJobs = [...daemonJobs, ...localJobs];
    if (allJobs.length === 0) {
      crawlerTableBody.innerHTML = `<tr><td colspan="5" style="color: var(--text-muted); text-align: center;">No crawl jobs running or recorded.</td></tr>`;
      return;
    }

    allJobs.forEach((job) => {
      const tr = document.createElement("tr");

      const idTd = document.createElement("td");
      idTd.textContent = job.url || job.id;

      const modeTd = document.createElement("td");
      modeTd.textContent = job.mode || "category";

      const statusTd = document.createElement("td");
      statusTd.textContent = job.status || "pending";

      const linksTd = document.createElement("td");
      const count = job.discovered_links ? job.discovered_links.length : (job.items ? job.items.length : 0);
      linksTd.textContent = `${count} links`;

      const actionsTd = document.createElement("td");
      const openBtn = document.createElement("button");
      openBtn.textContent = "Open Output";
      openBtn.className = "btn btn-secondary";
      openBtn.addEventListener("click", () => {
        fetch(`http://127.0.0.1:8765/open?job=${job.id}`).catch(() => alert("Could not open output path."));
      });
      actionsTd.appendChild(openBtn);

      tr.appendChild(idTd);
      tr.appendChild(modeTd);
      tr.appendChild(statusTd);
      tr.appendChild(linksTd);
      tr.appendChild(actionsTd);

      crawlerTableBody.appendChild(tr);
    });
  }

  async function renderTranscriberTable() {
    transcriberTableBody.innerHTML = "";
    const daemonJobs = await fetchDaemonJobs("transcribe");
    const localJobs = settingsData.transcriptionJobs || [];

    const allJobs = [...daemonJobs, ...localJobs];
    if (allJobs.length === 0) {
      transcriberTableBody.innerHTML = `<tr><td colspan="5" style="color: var(--text-muted); text-align: center;">No transcription jobs running or recorded.</td></tr>`;
      return;
    }

    allJobs.forEach((job) => {
      const tr = document.createElement("tr");

      const titleTd = document.createElement("td");
      titleTd.textContent = job.title || job.url;

      const statusTd = document.createElement("td");
      statusTd.textContent = job.status || "pending";

      const progTd = document.createElement("td");
      progTd.textContent = `${job.progress || (job.status === "completed" ? 100 : 0)}%`;

      const outTd = document.createElement("td");
      outTd.textContent = job.result ? (job.result.clean_docx ? "Dual DOCX ready" : "Processing") : "Queued";

      const actionsTd = document.createElement("td");
      const openBtn = document.createElement("button");
      openBtn.textContent = "Open Transcripts";
      openBtn.className = "btn btn-secondary";
      openBtn.addEventListener("click", () => {
        fetch(`http://127.0.0.1:8765/open?job=${job.id}`).catch(() => alert("Could not open transcripts folder."));
      });
      actionsTd.appendChild(openBtn);

      tr.appendChild(titleTd);
      tr.appendChild(statusTd);
      tr.appendChild(progTd);
      tr.appendChild(outTd);
      tr.appendChild(actionsTd);

      transcriberTableBody.appendChild(tr);
    });
  }

  function renderAdaptersTable() {
    adaptersTableBody.innerHTML = "";
    const builtinAdapters = [
      { id: "youtube", domainPattern: "youtube.com", customSelectors: { article: "ytd-watch-flexy" }, enabled: true },
      { id: "instagram", domainPattern: "instagram.com", customSelectors: { article: "article" }, enabled: true },
      { id: "reddit", domainPattern: "reddit.com", customSelectors: { article: "shreddit-post" }, enabled: true }
    ];
    const userAdapters = settingsData.siteAdapters || [];
    const allAdapters = [...builtinAdapters, ...userAdapters];

    allAdapters.forEach((adapter) => {
      const tr = document.createElement("tr");

      const domainTd = document.createElement("td");
      domainTd.textContent = adapter.domainPattern;

      const selectorTd = document.createElement("td");
      selectorTd.textContent = adapter.customSelectors?.article || "default";

      const statusTd = document.createElement("td");
      statusTd.textContent = adapter.enabled ? "Active" : "Disabled";

      const actionsTd = document.createElement("td");
      const toggleBtn = document.createElement("button");
      toggleBtn.textContent = adapter.enabled ? "Disable" : "Enable";
      toggleBtn.className = "btn btn-secondary";
      toggleBtn.addEventListener("click", async () => {
        adapter.enabled = !adapter.enabled;
        await saveSettings(settingsData);
        renderAdaptersTable();
      });
      actionsTd.appendChild(toggleBtn);

      tr.appendChild(domainTd);
      tr.appendChild(selectorTd);
      tr.appendChild(statusTd);
      tr.appendChild(actionsTd);

      adaptersTableBody.appendChild(tr);
    });
  }

  startCrawlBtn.addEventListener("click", async () => {
    const url = crawlUrlInput.value.trim();
    if (!url) {
      alert("Please enter a valid URL to crawl.");
      return;
    }
    const mode = crawlModeSelect.value;
    const depth = parseInt(crawlDepthInput.value, 10) || 2;

    try {
      const res = await fetch("http://127.0.0.1:8765/crawl", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, mode, depth })
      });
      if (res.ok) {
        alert("Crawl job launched successfully!");
        crawlUrlInput.value = "";
        renderCrawlerTable();
      } else {
        alert("Local helper returned status " + res.status);
      }
    } catch {
      alert("Could not connect to Mac Helper Daemon on 127.0.0.1:8765.");
    }
  });

  compileHandbookBtn.addEventListener("click", async () => {
    try {
      const res = await fetch("http://127.0.0.1:8765/compile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: "Browser Shield Sovereignty Handbook",
          subtitle: "Master Volume of Compiled Web Captures",
          articles: [
            { title: "Browser Shield Architecture Guide", domain: "browser-shield.local", capturedAt: new Date().toISOString(), content: "<h1>Browser Shield Master Handbook</h1><p>Full sovereign web document compilation with Table of Contents.</p>" }
          ]
        })
      });
      if (res.ok) {
        const data = await res.json();
        alert(`Compiled Master Volume Handbook successfully: ${data.handbook_path}`);
      } else {
        alert("Failed to compile master volume.");
      }
    } catch {
      alert("Could not reach Mac Helper Daemon at 127.0.0.1:8765.");
    }
  });

  startTranscribeBtn.addEventListener("click", async () => {
    const url = transcribeUrlInput.value.trim();
    if (!url) {
      alert("Please enter a video URL to transcribe.");
      return;
    }
    try {
      const res = await fetch("http://127.0.0.1:8765/transcribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url })
      });
      if (res.ok) {
        alert("Video transcription job enqueued!");
        transcribeUrlInput.value = "";
        renderTranscriberTable();
      } else {
        alert("Helper daemon returned an error.");
      }
    } catch {
      alert("Could not reach Mac Helper Daemon at 127.0.0.1:8765.");
    }
  });

  addAdapterBtn.addEventListener("click", async () => {
    const pattern = adapterDomainInput.value.trim();
    const selector = adapterSelectorInput.value.trim();
    if (!pattern) return;

    settingsData.siteAdapters = settingsData.siteAdapters || [];
    settingsData.siteAdapters.push({
      id: Date.now().toString(),
      domainPattern: pattern,
      enabled: true,
      customSelectors: { article: selector || "article" }
    });

    await saveSettings(settingsData);
    adapterDomainInput.value = "";
    adapterSelectorInput.value = "";
    renderAdaptersTable();
  });

  const monitorUrlInput = document.getElementById("monitorUrlInput") as HTMLInputElement;
  const monitorTitleInput = document.getElementById("monitorTitleInput") as HTMLInputElement;
  const monitorIntervalSelect = document.getElementById("monitorIntervalSelect") as HTMLSelectElement;
  const addMonitorBtn = document.getElementById("addMonitorBtn") as HTMLButtonElement;
  const monitorsTableBody = document.getElementById("monitorsTableBody") as HTMLElement;

  async function renderMonitorsTable() {
    monitorsTableBody.innerHTML = "";
    let daemonMonitors: any[] = [];
    try {
      const res = await fetch("http://127.0.0.1:8765/monitors");
      if (res.ok) {
        const data = await res.json();
        daemonMonitors = data.monitors || [];
      }
    } catch {}

    const localMonitors = settingsData.monitoredSites || [];
    const allMonitors = [...daemonMonitors, ...localMonitors];

    if (allMonitors.length === 0) {
      monitorsTableBody.innerHTML = `<tr><td colspan="5" style="color: var(--text-muted); text-align: center;">No automated site monitors configured.</td></tr>`;
      return;
    }

    allMonitors.forEach((mon) => {
      const tr = document.createElement("tr");

      const titleTd = document.createElement("td");
      // Built with textContent: titles and URLs come from the helper or saved
      // settings and must never be parsed as HTML on this extension page.
      const titleStrong = document.createElement("strong");
      titleStrong.textContent = mon.title || "Monitored Site";
      const urlSmall = document.createElement("small");
      urlSmall.style.color = "var(--text-muted)";
      urlSmall.textContent = mon.url || "";
      titleTd.append(titleStrong, document.createElement("br"), urlSmall);

      const schedTd = document.createElement("td");
      const hours = mon.intervalHours || 24;
      schedTd.textContent = hours >= 168 ? "Every 7 Days" : `Every ${hours}h`;

      const checkedTd = document.createElement("td");
      checkedTd.textContent = mon.lastCheckedAt ? new Date(mon.lastCheckedAt).toLocaleTimeString() : "Pending";

      const linksTd = document.createElement("td");
      linksTd.textContent = `${mon.knownLinksCount || 0} links cataloged`;

      const actionsTd = document.createElement("td");
      const delBtn = document.createElement("button");
      delBtn.textContent = "Stop Watching";
      delBtn.className = "btn btn-danger";
      delBtn.addEventListener("click", async () => {
        try {
          await fetch("http://127.0.0.1:8765/monitors/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: mon.id })
          });
        } catch {}
        settingsData.monitoredSites = (settingsData.monitoredSites || []).filter((m) => m.id !== mon.id);
        await saveSettings(settingsData);
        renderMonitorsTable();
      });
      actionsTd.appendChild(delBtn);

      tr.appendChild(titleTd);
      tr.appendChild(schedTd);
      tr.appendChild(checkedTd);
      tr.appendChild(linksTd);
      tr.appendChild(actionsTd);

      monitorsTableBody.appendChild(tr);
    });
  }

  addMonitorBtn.addEventListener("click", async () => {
    const url = monitorUrlInput.value.trim();
    if (!url) {
      alert("Please enter a valid target URL to monitor.");
      return;
    }
    const title = monitorTitleInput.value.trim() || url;
    const intervalHours = parseInt(monitorIntervalSelect.value, 10) || 24;
    const monItem = {
      id: Date.now().toString(),
      url,
      title,
      intervalHours,
      enabled: true,
      lastCheckedAt: new Date().toISOString()
    };

    try {
      await fetch("http://127.0.0.1:8765/monitors", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(monItem)
      });
    } catch {}

    settingsData.monitoredSites = settingsData.monitoredSites || [];
    settingsData.monitoredSites.push(monItem);
    await saveSettings(settingsData);

    monitorUrlInput.value = "";
    monitorTitleInput.value = "";
    alert(`Auto-Sync activated for ${title}! Browser Shield will now re-scan this site daily for new content.`);
    renderMonitorsTable();
  });

  renderGlobalSettings();
  renderRulesTable();
  renderRedirectsTable();
  renderCrawlerTable();
  renderTranscriberTable();
  renderAdaptersTable();
  renderMonitorsTable();
});
