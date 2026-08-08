# Handoff Report — Explorer 1 (Codebase & Extension Architecture Explorer)

## 1. Observation

### Codebase & File Structure Survey
The project at `/Users/anthony/Projects/browser-shield` is a TypeScript monorepo with browser extensions (Chrome MV3 & Safari) and a macOS SwiftUI container app.

- **Monorepo Structure**:
  - `apps/macos-container/`: SwiftUI host application (`BrowserShieldApp.swift`, `ContentView.swift`).
  - `packages/core/`: Core behavior protection engine:
    - `selection.ts`, `contextmenu.ts`, `autoplay.ts`, `tracking.ts`, `modifier-links.ts` (Phase 1 shields).
    - `media.ts`, `inspector.ts`, `snippets.ts`, `redirect.ts`, `privacy.ts` (Phase 2 shields & anti-fingerprinting).
    - `site-adapters/`: `youtube.ts`, `instagram.ts`, `reddit.ts`.
    - `tools/`: `capture.ts` (basic page capture to text/markdown), `transcribe.ts` (stub fetch to `127.0.0.1:8765/transcribe`).
    - `engine.ts`: Main bootstrapper coordinating setting loading and feature enablement.
  - `packages/settings/`: 3-tier precedence settings schema and storage:
    - `schema.ts`: Defines `FeatureSettings`, `DomainRule`, `RedirectRule`, `StorageSchema`, and `DEFAULT_STORAGE_DATA`.
    - `storage.ts`: Loads/saves settings from `chrome.storage.local` with fallback to `localStorage`.
    - `matcher.ts`: Normalizes domain hostnames and resolves policy precedence (Global -> Preset -> Domain Overrides).
  - `packages/ui/`: Shared UI components for Popup and Options:
    - `popup.html`, `popup.ts`, `popup.css`: Popup UI with domain master toggle, quick action buttons, and active protection toggles.
    - `options.html`, `options.ts`, `options.css`: Options dashboard with tabs for Global Settings, Domain Rules, Custom Code, Pattern Redirects, and Import/Export.
  - `extensions/`: Extension manifest files and entry points:
    - `chrome/`: `manifest.json` (MV3), `background.ts`, `content-script.ts`.
    - `safari/`: `manifest.json` (MV3).
  - `tests/`: `engine.test.ts` (8 Vitest unit tests verifying domain matcher, tracking parameter stripper, and exit link unwrapper).
  - `build.js`: Vite-based build runner that compiles TypeScript modules into `dist/chrome` and duplicates bundle to `dist/safari`.

### Verification Commands & Results
- **Unit Tests**:
  - Command: `npm_config_cache=/tmp/npm-cache npm test`
  - Result: 8 tests passed in 348ms (`tests/engine.test.ts`).
- **Build Script**:
  - Command: `npm_config_cache=/tmp/npm-cache npm run build`
  - Result: Exit code 0. Compiled `dist/chrome/` and `dist/safari/` containing `content-script.js`, `background.js`, `popup.html`, `options.html`, `popup.js`, `options.js`, and `storage.js`.

---

## 2. Logic Chain

### Current State Assessment
1. The repository has a solid Phase 1 & Phase 2 foundation in `packages/core/`, `packages/settings/`, and `packages/ui/`.
2. The build and test pipelines are working cleanly with Vite and Vitest.
3. Requirements R1 through R5 represent a significant expansion into a unified web sovereignty, crawler, document compiler, video transcriber, CLI, and helper daemon suite.

### Comprehensive Gap Analysis (R1 through R5)

#### R1. Web Crawler & Batch Capture Engine
- **Existing**: `packages/core/src/tools/capture.ts` extracts basic innerText and title of the active tab.
- **Missing**:
  1. *Category & Site Crawler*: Recursive index scanner parsing category pages (`a[href]`), discovering article/video links, link filtering, building editable queues, and processing in configurable batch sizes.
  2. *Multi-Tab / Link Scanner*: Scanning active open tabs (`chrome.tabs.query`) or selected DOM links into a 1-click batch queue.
  3. *Background Domain Archiver*: Mirroring specified domain sections into structured offline folders.
  4. *Queue Data Models & State Persistence*: Extending `StorageSchema` with `crawlerQueue`, `activeCrawlJobs`, and state sync between background service worker, popup, options UI, and Mac helper daemon.

#### R2. Document Compiler & Output Formatter (Website-to-Word Engine)
- **Existing**: `downloadCapturedArticleAsText()` creates raw `.md` text downloads via browser blob.
- **Missing**:
  1. *Rich Content Extraction*: Structuring document AST with headings (h1-h6), paragraphs, code blocks, tables, image URLs/base64 data, and stripped non-content DOM elements.
  2. *Dual Output Generation*:
     - Individual `.docx` / Markdown files per page saved to `~/Downloads/Website Captures/`.
     - Single Compiled Master Volume / Handbook `.docx` with Title Page, auto-generated Table of Contents, chapter breaks, and formatted headers/footers.
  3. *Docx Generation Library*: Integrating `docx` NPM package in build or Python `python-docx` in local Mac helper.

#### R3. Complete Video Transcriber Suite
- **Existing**: `packages/core/src/tools/transcribe.ts` sends basic fetch POST to `http://127.0.0.1:8765/transcribe`.
- **Missing**:
  1. *Video Embed Auto-Detector*: Scanning pages for embedded video elements (`iframe[src*="youtube"]`, `iframe[src*="vimeo"]`, `<video>`, LMS media players).
  2. *Multi-Video Batch Queue*: Queueing multiple detected video URLs into a batch processing queue.
  3. *Mac Helper Integration*: Backend trigger for `yt-dlp` download + `mlx-whisper` transcription model.
  4. *Dual Transcript Formatting*:
     - Timestamped `.docx` document with timecodes.
     - Clean Reading transcript `.docx` / `.md` (stripping Whisper hallucination loops, repetitive patterns, filler words).
     - Target save path: `~/Documents/Video Transcripts/`.

#### R4. Mac Helper Daemon, Terminal CLI, & Local Web App
- **Existing**: Stub endpoint reference `http://127.0.0.1:8765`.
- **Missing**:
  1. *Mac Helper Daemon*: Python or Node HTTP server running on `http://127.0.0.1:8765` handling `/crawl`, `/transcribe`, `/capture`, `/status`, `/queue`, and `/library`.
  2. *LaunchAgent Setup*: `com.anthony.browser-shield-helper.plist` configuration and installer script for persistence on macOS login.
  3. *Terminal CLI*: `browser-shield` CLI binary/script supporting `browser-shield crawl <url>`, `browser-shield transcribe <url>`, and `browser-shield capture <url>`.
  4. *Local Web Dashboard*: Web dashboard served at `http://127.0.0.1:8765` showing active crawl queues, transcription status, and document library.

#### R5. Extension UI Unification (Chrome & Safari)
- **Existing**: Basic popup and options UI.
- **Missing**:
  1. *Popup UI Unification*: 1-click action buttons: "Crawl Site", "Capture Article to Word", "Transcribe Video", "Hide Element" + Multi-Tab Link Scanner.
  2. *Options UI Unification*: New interactive tabs/panels:
     - Crawler Queue Manager
     - Transcriber Queue Manager
     - Site Adapters Editor
     - Custom CSS/JS Editor
     - Pattern Redirects Manager
  3. *Cross-Context Messaging*: Service worker <-> Content script <-> Options/Popup <-> Mac Helper IPC.

---

## 3. Caveats

1. **Mac Environment Quirks**:
   - `npm_config_cache=/tmp/npm-cache` MUST prefix all `npx` / `npm` commands because `~/.npm` contains root-owned files.
   - macOS TCC Privacy Permissions: LaunchAgents cannot directly read `~/Documents`, `~/Desktop`, or `~/Downloads` if sandboxed; the helper daemon must run as a user-level process with correct filesystem path access.
   - ffmpeg / Whisper dependencies: `mlx-whisper` and `yt-dlp` rely on local Mac Python environment and `ffmpeg` path availability.

2. **Chrome MV3 & Safari Web Extension Compatibility**:
   - Ephemeral Service Worker in Chrome MV3: State must be stored in `chrome.storage.local` or `chrome.storage.session`, not top-level variables.
   - Safari MV3 differences: Ensure `manifest.json` features operate identically in both `dist/chrome` and `dist/safari`.

---

## 4. Conclusion

The `browser-shield` codebase is well-structured and cleanly modularized. To achieve the **Browser Shield Ultimate Suite** (R1-R5), the team should proceed with:
1. Expanding `packages/settings/src/schema.ts` to include Crawler and Transcriber queues and site adapter schemas.
2. Expanding `packages/core/src/tools/` with rich crawler engines (`crawler.ts`), document compilation (`compiler.ts`), and video detection (`video-detector.ts`).
3. Implementing the Mac Helper Daemon & CLI in a dedicated package (e.g. `packages/daemon/` or `apps/helper-daemon/`).
4. Upgrading `packages/ui/popup` and `packages/ui/options` to expose the new managers and 1-click action buttons.

---

## 5. Verification Method

To verify the codebase setup and implementation integrity:

1. **Run Unit Tests**:
   ```bash
   npm_config_cache=/tmp/npm-cache npm test
   ```
   *Expected output*: All Vitest tests pass cleanly.

2. **Run Extension Build**:
   ```bash
   npm_config_cache=/tmp/npm-cache npm run build
   ```
   *Expected output*: `dist/chrome` and `dist/safari` built cleanly with zero compilation errors.

3. **Inspect Output Directories**:
   Check `dist/chrome/manifest.json`, `dist/chrome/popup.html`, `dist/chrome/options.html`, `dist/safari/manifest.json`.
