# Handoff Report — Explorer 3: Web Crawler Engine, Document Compiler & Extension Options Manager

**Author:** Explorer 3 (Crawler, Document Compiler & Extension Options Explorer)  
**Target Project:** `browser-shield` (`/Users/anthony/Projects/browser-shield`)  
**Working Directory:** `/Users/anthony/Projects/browser-shield/.agents/explorer_3/`  
**Date:** 2026-08-07  

---

## 1. Observation

Direct observations from examining the codebase, specifications, system environment, and standing skills:

### 1.1 Existing Codebase & Architecture
- **Root Manifest & Toolchain**: `package.json` uses ES Modules (`"type": "module"`), bundling via Vite 5.2 and Vitest 1.5 (`build.js`).
- **Core Capture Tool (`packages/core/src/tools/capture.ts:6-36`)**:
  - Currently contains basic DOM scraping:
    ```typescript
    export function capturePageContent(): CapturedArticle {
      const title = document.title || "Untitled Article";
      const url = window.location.href;
      const domain = window.location.hostname;
      const capturedAt = new Date().toLocaleString();
      const articleEl = document.querySelector("article, main, .content, .post-content") || document.body;
      const clone = articleEl.cloneNode(true) as HTMLElement;
      clone.querySelectorAll("script, style, nav, footer, iframe, svg, button").forEach((el) => el.remove());
      const content = clone.innerText || clone.textContent || "";
      return { title, url, domain, capturedAt, content: content.trim() };
    }
    ```
  - `downloadCapturedArticleAsText()` downloads plain Markdown via blob (`capture.ts:38-45`).
- **Video Transcriber Bridge (`packages/core/src/tools/transcribe.ts:6-28`)**:
  - Triggers HTTP POST request to `http://127.0.0.1:8765/transcribe`.
- **Storage Schema (`packages/settings/src/schema.ts:44-50`)**:
  - `StorageSchema` defines `schemaVersion`, `globalSettings`, `presets`, `domainRules`, and `redirectRules`. It lacks queue management structures (`crawlJobs`, `transcriptionJobs`) and site adapter settings.
- **Options UI (`packages/ui/options.html:20-26`)**:
  - Sidebar navigation currently has 5 tabs: Global Settings, Domain Rules, Custom Code (CSS/JS), Pattern Redirects, Import/Export.
  - Missing managers: Crawler Queue Manager, Transcriber Queue Manager, Site Adapters Editor.

### 1.2 System Environment & Toolchain Facts
- Command `python3 -c "import docx; print(docx.__version__)"` succeeded with output `1.2.0`.
- System has `python-docx` 1.2.0 installed on macOS.
- Per `docx-reports/SKILL.md`: `python-docx` 1.2.0 is available; pandoc and LibreOffice are **not** installed.

---

## 2. Logic Chain

From the observed code and requirements, we construct the step-by-step reasoning for building the Crawler Engine, Document Compiler, and Options Managers:

### 2.1 Web Crawler & Batch Capture Engine Design (R1)
1. **Three Crawling Modes**:
   - **Mode 1: Category & Site Crawler**: Discovers sub-article URLs on category index pages using DOM selectors (`a[href]`, `.pagination`, `a[rel="next"]`). Filters external links, duplicates, and non-article paths. Pushes discovered URLs to an editable queue before execution.
   - **Mode 2: Multi-Tab / Link Scanner**: Uses `chrome.tabs.query({ currentWindow: true })` to capture active browser tabs, or extracts links from the user's text selection into a 1-click batch queue.
   - **Mode 3: Background Domain Archiver**: Performs bounded BFS/DFS crawling scoped to a domain/sub-path (`depth <= N`). Maintains `visitedSet` in `chrome.storage.local` to enable pause/resume and survive MV3 service worker termination.
2. **Queue State & Worker Concurrency**:
   - Jobs are stored in `chrome.storage.local` under `browser_shield_crawl_jobs`.
   - Each job manages items with state transitions: `pending` -> `crawling` -> `completed` | `failed`.
   - Concurrency limit default is 2 to prevent rate-limiting.

### 2.2 Document Compiler & Article Extraction Algorithm (R2)
1. **DOM Extraction Algorithm**:
   - Target container discovery: `article`, `main`, `[role="main"]`, `.post-content`, `#content`.
   - Structural AST parsing: Extracts title (`og:title` -> `h1`), published timestamp (`article:published_time` -> `<time>`), headings (`H1-H6`), text paragraphs, nested lists, blockquotes, preformatted code, inline tables, and hero/content images.
   - Cleaning filter: Strips `script`, `style`, `nav`, `footer`, `header`, `.sidebar`, `.comments`, `.ad-container`, modal popups.
2. **Dual Output Formatting**:
   - **Individual Files**: Saves individual `.md` and `.docx` files to `~/Downloads/Website Captures/{Domain}/{Sanitized_Title}.docx`.
   - **Master Volume / Handbook `.docx`**:
     - Follows `docx-reports/SKILL.md` conventions.
     - Includes Cover / Title Page, native Table of Contents (`{ TOC \o "1-3" \h \z \u }`), Executive Summary metadata table, and Chapter section breaks per article.
3. **Compiler Architecture**:
   - Client-side (`packages/core/src/compiler/markdown.ts`) generates GFM Markdown.
   - Mac Helper Daemon (`http://127.0.0.1:8765/compile-docx`) executes a Python script (`build_master_volume.py`) using `python-docx` 1.2.0 to write `.docx` files directly to `~/Downloads/Website Captures/` with zero browser dialog popups.

### 2.3 Extension Options Manager Unification (R5)
The Options UI (`packages/ui/options.html`) must be expanded into a unified dashboard with 5 specialized managers:
1. **Crawler Queue Manager**: Real-time progress bar, queue item table (checkbox, URL, title, status badge, action buttons), and controls (Start, Pause, Clear, Add URL).
2. **Transcriber Queue Manager**: Daemon status health indicator (`127.0.0.1:8765`), batch video queue, progress state (yt-dlp download -> mlx-whisper transcription), and links to generated timestamped & clean reading `.docx` files.
3. **Site Adapters Editor**: Toggle controls for built-in adapters (YouTube Shorts/Ads, Instagram Login Wall, Reddit Popups, Cloudflare Pass-Through) plus custom site selector overrides.
4. **Custom CSS/JS Editor**: Visual code textareas for domain-scoped CSS (document_start) and JS snippet injection.
5. **Pattern Redirects Manager**: Pattern matcher table (Regex/Wildcard -> Target URL) with live test tool and preset library (Reddit -> Old Reddit, Twitter -> Nitter).

---

## 3. Caveats

1. **MV3 Service Worker Lifecycle**: Chrome MV3 background workers terminate after 30 seconds of inactivity. Crawl state **must** be continuously persisted to `chrome.storage.local` so the engine can resume interrupted jobs seamlessly upon wake-up.
2. **CORS & Fetch Limits**: Fetching external article HTML from background scripts can hit CORS restrictions if host permissions aren't declared. Manifest permissions must include `"<all_urls>"` or `"*://*/*"`.
3. **No Pandoc / No LibreOffice**: The Mac toolchain relies strictly on `python-docx` 1.2.0. Visual verification of generated `.docx` documents should use `textutil -convert html` or headless Chrome rendering.

---

## 4. Conclusion

`browser-shield` requires a modular architecture for crawling, document compilation, and settings management:
- **`packages/core/src/crawler/`**: Implements 3 crawl modes, queue state machine, and tab/link scanner.
- **`packages/core/src/compiler/`**: Implements DOM article extraction, Markdown dual exporter, and HTTP payload bridge to local Mac Helper daemon.
- **`apps/macos-container/scripts/build_master_volume.py`**: Python script using `python-docx` 1.2.0 to compile single articles and Master Volume handbooks.
- **`packages/ui/options.html` & `options.ts`**: Expands Options page to feature 5 interactive manager tabs adhering to `build-polished-apps/SKILL.md` UI quality standards.

---

## 5. Verification Method

To verify Explorer 3's domain once implemented:

1. **Crawler Engine Verification**:
   - Execute Vitest unit tests: `npm test`.
   - Run category crawler against test fixture (`tests/fixtures/test-hostile.html`), confirming queue item extraction and status transitions (`pending` -> `completed`).
2. **Document Compiler Verification**:
   - Generate individual article `.docx` and Master Volume handbook:
     ```bash
     python3 apps/macos-container/scripts/build_master_volume.py --input /path/to/extracted_articles.json --output "~/Downloads/Website Captures/Master_Volume.docx"
     ```
   - Convert `.docx` to HTML for headless visual check:
     ```bash
     textutil -convert html ~/Downloads/Website\ Captures/Master_Volume.docx -output /tmp/master_check.html
     ```
3. **Extension UI & Options Verification**:
   - Run `npm run build` to verify Chrome and Safari bundles compile cleanly to `dist/chrome` and `dist/safari`.
   - Load `dist/chrome` into Chrome via `chrome://extensions` and test all 5 Options tabs (Crawler Queue, Transcriber Queue, Site Adapters, Custom CSS/JS, Pattern Redirects).
