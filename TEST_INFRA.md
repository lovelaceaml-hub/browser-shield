# Browser Shield Ultimate Suite — E2E Testing Infrastructure & Strategy (`TEST_INFRA.md`)

> **Historical, not the current test plan.** This is the August 2026 design from an earlier agent run. Some of it never existed (an Express daemon, a `browser-shield` CLI, Playwright and Supertest). Follow the full-suite rule in [AGENTS.md](AGENTS.md): full suites such as `npm test` run only with Anthony's explicit approval for that run; otherwise run only the focused checks tied to a change.

## 1. Executive Summary & Testing Philosophy

This document outlines the End-to-End (E2E) testing architecture and strategy for **Browser Shield Ultimate Suite**, a unified web sovereignty, crawler, document compiler, video transcriber, and privacy protection platform for macOS Safari and Chrome.

### Core Testing Principles
1. **Requirement-Driven Verification**: Every test case directly traces back to requirements R1 through R5 defined in the master specification (`ORIGINAL_REQUEST.md`).
2. **Opaque-Box Methodology**: Tests interact with system boundaries (HTTP REST APIs, CLI binaries, extension popup DOMs, file system outputs) without relying on internal code implementation details.
3. **Four-Tier Hierarchy**:
   - **Tier 1: Feature Coverage**: Comprehensive verification of core functional capabilities (≥5 test cases per feature for R1–R5).
   - **Tier 2: Boundary & Corner Cases**: Edge condition, error handling, scale, and environment limit testing (≥5 boundary cases per feature).
   - **Tier 3: Cross-Feature Combinations**: Pairwise interaction testing across independent system components.
   - **Tier 4: Real-World Application Scenarios**: Full end-to-end user workflows matching production usage.
4. **Strict Output Verification**: File artifacts (`.docx` handbooks, `.md` pages, transcript files) created in `~/Downloads/Website Captures/` and `~/Documents/Video Transcripts/` are verified for existence, non-zero size, formatting integrity, and content completeness.

---

## 2. Requirement Mapping Matrix (R1 – R5)

| Requirement ID | Requirement Category | Testable Feature Modules |
| :--- | :--- | :--- |
| **R1** | Web Crawler & Batch Capture Engine | **F1.1**: Category & Site Crawler Mode<br>**F1.2**: Multi-Tab / Link Scanner Mode<br>**F1.3**: Background Domain Archiver Mode |
| **R2** | Document Compiler & Output Formatter | **F2.1**: Article Extraction & Sanitation Engine<br>**F2.2**: Dual Output Generation (Per-Page `.docx`/`.md` + Master Handbook `.docx` with ToC) |
| **R3** | Complete Video Transcriber Suite | **F3.1**: Video Embed Detector & Batch Queue<br>**F3.2**: Mac Helper Daemon AI Transcription Pipeline (`yt-dlp` + `mlx-whisper`)<br>**F3.3**: Dual Transcript Formatter (Timestamped `.docx` + Clean Reading `.docx`) |
| **R4** | Mac Helper Daemon, Terminal CLI, & Web App | **F4.1**: Mac Helper REST Daemon (`http://127.0.0.1:8765`) & Launchd Plist<br>**F4.2**: Terminal CLI (`browser-shield crawl`, `transcribe`, `capture`)<br>**F4.3**: Local Web Dashboard (`http://127.0.0.1:8765`) |
| **R5** | Extension UI Unification (Chrome & Safari) | **F5.1**: Extension Popup UI (1-click action triggers)<br>**F5.2**: Options Page UI (Interactive Queue Managers, Adapters, Custom CSS/JS)<br>**F5.3**: Extension Bundle Build & Cross-Browser Compatibility (Chrome MV3 + Safari) |

---

## 3. Test Runner Strategy & Execution Framework

### 3.1 Evaluation of Test Infrastructure

| Component | Existing Setup | Evaluation & Strategy | Recommended Runner |
| :--- | :--- | :--- | :--- |
| **Core Logic & Engine** | Vitest `^1.5.0` (`npm test`) | **Excellent performance**. Fast TypeScript execution, zero-config ESM support. Used for domain matching, URL parameter stripping, storage schemas, and document formatting unit/integration logic. | **Vitest** (`vitest run`) |
| **Extension UI (Popup & Options)** | Vite build script (`build.js`) | HTML & TypeScript popup/options pages need DOM interaction testing. Vitest JSDOM for component tests + Playwright Browser Automation for live Chrome extension MV3 popups. | **Vitest + JSDOM** (unit UI) / **Playwright** (E2E browser) |
| **Helper Daemon REST API** | Express / HTTP on `127.0.0.1:8765` | REST endpoint calls (`POST /transcribe`, `POST /crawl`, `GET /status`) tested via HTTP client library against mock and live server. | **Vitest / Supertest** |
| **Terminal CLI** | Binary `browser-shield` command | Shell command invocation, stdin/stdout parsing, exit code checks, parameter validation. | **Vitest Process Runner** (`child_process.execFile`) |

### 3.2 Mocking vs Real Execution Boundaries
- **Unit & Contract Level**: Mock external binaries (`yt-dlp`, `mlx-whisper`) to test error handling, queue ordering, and file formatting rapidly without waiting for full audio ML inference.
- **Integration & E2E Level**: Execute real process boundaries against local server `127.0.0.1:8765`, real DOM nodes, and temporary disk output directories.

### 3.3 Disk File System Sandboxing
All E2E tests generating output files operate within sandboxed test directories or verify target system paths with pre/post-test cleanup hooks:
- Target captures path: `~/Downloads/Website Captures/`
- Target transcripts path: `~/Documents/Video Transcripts/`

---

## 4. Test Case Matrix — 4-Tier Requirement Coverage

### 4.1 Tier 1: Feature Coverage Matrix (≥5 Test Cases per Feature Module)

#### Feature R1: Web Crawler & Batch Capture Engine
- **TC-R1-01 (Category Crawler Link Discovery)**: Crawling a category index page extracts all valid sub-article URLs and constructs an editable queue data structure.
- **TC-R1-02 (Multi-Tab Link Scanner)**: Scanning open browser tabs extracts active tab URLs into a 1-click batch download queue.
- **TC-R1-03 (Background Domain Archiver Mirroring)**: Domain archiver mode recursively downloads domain section pages into structured offline document folders matching URL hierarchy.
- **TC-R1-04 (Crawler Batch Queue Lifecycle)**: Crawler queue updates item state sequentially: `Pending` -> `Processing` -> `Completed` -> `Failed`.
- **TC-R1-05 (Selected Links Context Menu Scanner)**: Selecting multiple hyperlinked elements on a page and triggering batch capture adds selected URLs to active crawler queue.

#### Feature R2: Document Compiler & Output Formatter
- **TC-R2-01 (Clean Article Extraction)**: Extractor captures page title, domain hostname, capture timestamp, main article text, heading hierarchy, and inline images while stripping scripts, nav, footer, and ads.
- **TC-R2-02 (Per-Page Output Generation)**: Capturing a single article writes both individual `.docx` and Markdown (`.md`) files to `~/Downloads/Website Captures/`.
- **TC-R2-03 (Master Volume Handbook Compilation)**: Compiling a batch of 5 captured articles produces a single Master Volume `.docx` containing a Title Page, auto-generated Table of Contents, and structured chapter breaks.
- **TC-R2-04 (Inline Image Embedding in Word)**: Images in source articles are fetched, optimized, and cleanly embedded inside output `.docx` documents without broken reference links.
- **TC-R2-05 (Markdown Frontmatter Generation)**: Markdown outputs include YAML frontmatter block containing metadata (`title`, `url`, `domain`, `capturedAt`).

#### Feature R3: Complete Video Transcriber Suite
- **TC-R3-01 (Video Embed Auto-Detection)**: Engine automatically detects YouTube, Vimeo, and LMS video iframe/video embeds on active webpage.
- **TC-R3-02 (Transcriber Helper API Dispatch)**: Clicking "Transcribe Video" issues a valid `POST http://127.0.0.1:8765/transcribe` JSON payload containing target video URL.
- **TC-R3-03 (Timestamped Word Transcript Generation)**: Helper pipeline downloads audio via `yt-dlp`, runs `mlx-whisper`, and generates a timestamped `.docx` transcript file in `~/Documents/Video Transcripts/`.
- **TC-R3-04 (Clean Reading Transcript Formatting)**: Clean reading transcript post-processor strips hallucination loops, repeated tokens, and filler words (`um`, `uh`, `like`) from the final output.
- **TC-R3-05 (Batch Video Queue Processing)**: Submitting multiple video URLs processes queue items sequentially without overwhelming local GPU/CPU resources.

#### Feature R4: Mac Helper Daemon, Terminal CLI, & Web App
- **TC-R4-01 (Daemon REST Endpoint Status)**: `GET http://127.0.0.1:8765/status` returns HTTP 200 JSON with daemon uptime, queue lengths, and active job status.
- **TC-R4-02 (CLI Help Command)**: Executing `browser-shield --help` outputs usage instructions listing `crawl`, `transcribe`, and `capture` subcommands.
- **TC-R4-03 (CLI Crawl Command Execution)**: Executing `browser-shield crawl <url>` initiates crawling job and outputs queue progress to stdout.
- **TC-R4-04 (CLI Transcribe Command Execution)**: Executing `browser-shield transcribe <url>` posts job to local helper and prints status updates.
- **TC-R4-05 (Local Web Dashboard Interface)**: Accessing `http://127.0.0.1:8765` in browser displays active crawl queues, transcription status indicators, and searchable document library UI.

#### Feature R5: Extension UI Unification (Chrome & Safari)
- **TC-R5-01 (Extension Popup Quick Action: Crawl Site)**: Clicking "Crawl Site" button in popup UI initializes category crawler on active domain.
- **TC-R5-02 (Extension Popup Quick Action: Capture Article)**: Clicking "Capture Article to Word" in popup triggers content extraction and file download.
- **TC-R5-03 (Extension Popup Quick Action: Transcribe Video)**: Clicking "Transcribe Video" triggers video helper API request and shows confirmation badge.
- **TC-R5-04 (Extension Popup Quick Action: Hide Element)**: Clicking "Hide Element" activates interactive element picker overlay on webpage.
- **TC-R5-05 (Options Page Queue Managers & Adapters Editor)**: Options page renders interactive Crawler Queue Manager, Transcriber Queue Manager, Site Adapters Editor, and Custom CSS/JS Editor with save persistence.

---

### 4.2 Tier 2: Boundary & Corner Cases Matrix (≥5 Edge Cases per Feature Module)

#### Feature R1: Web Crawler Boundaries
- **TC-R1-B01 (Circular Link Loop Prevention)**: Category page with circular links (`pageA -> pageB -> pageA`) detects previously visited URLs and prevents infinite loops.
- **TC-R1-B02 (Massive Link Index Scaling)**: Category page containing 10,000+ links caps queue growth according to max-depth/max-items limits without exhausting memory.
- **TC-R1-B03 (Non-HTML Asset Filtering)**: Crawler ignores non-HTML links (PDFs, ZIPs, binary downloads, image files) during link discovery.
- **TC-R1-B04 (Network Error & 404 Resilience)**: Crawler gracefully handles 404, 500, or connection timeout errors on sub-links, marking individual queue items as `Failed` while continuing batch execution.
- **TC-R1-B05 (Paywall / Anti-Bot Redirect Handling)**: Crawler detects paywalls or CAPTCHA redirects, pauses affected item, and alerts user in queue manager UI.

#### Feature R2: Document Compiler Boundaries
- **TC-R2-B01 (Extreme Article Length Handling)**: Article with 500,000+ words compiles cleanly into `.docx` without string buffer overflow or memory corruption.
- **TC-R2-B02 (Unicode & Special Character Sanitation)**: Page titles and headings containing emojis, non-Latin UTF-8 scripts (CJK, Arabic, Cyrillic), and illegal filename characters (`/ \ : * ? " < > |`) sanitize safely for disk file creation.
- **TC-R2-B03 (Empty Body & Title Fallback)**: Webpage missing `<title>` tag or main body text falls back to default domain title and captures available metadata without crashing.
- **TC-R2-B04 (Broken Image Source Recovery)**: Article containing 404 broken `<img>` tags gracefully skips unresolvable images without failing the overall `.docx` document compilation.
- **TC-R2-B05 (Disk Write Access Denied)**: Read-only disk permissions on target directory `~/Downloads/Website Captures/` trigger explicit user error notification and fallback to staging directory.

#### Feature R3: Video Transcriber Boundaries
- **TC-R3-B01 (Silent / No-Audio Video Stream)**: Video file lacking audio track completes processing with an informative "No speech detected" transcript state instead of throwing unhandled error.
- **TC-R3-B02 (Long-Duration Video Processing)**: 4-hour lecture video transcribes in chunked batches without daemon process timeout or memory leaks.
- **TC-R3-B03 (Whisper Hallucination Loop Removal)**: Audio with silent sections causing Whisper to repeat identical phrases (e.g. "Thanks for watching" 100x) is detected and trimmed by clean reading post-processor.
- **TC-R3-B04 (Concurrent Request Flooding)**: Sending 10 simultaneous transcription POST requests queues items orderly without spawning redundant parallel `yt-dlp` instances.
- **TC-R3-B05 (Missing Helper Tool Binary)**: If `yt-dlp` or `mlx-whisper` is missing on Mac host, REST API returns clear JSON error response with installation guidance.

#### Feature R4: Daemon / CLI / Web App Boundaries
- **TC-R4-B01 (Port Collision Handling)**: If port `8765` is already bound by another process, daemon attempts fallback port or reports port conflict clearly.
- **TC-R4-B02 (Malformed CLI Arguments)**: Executing `browser-shield transcribe invalid-url-string` validates URL format before sending HTTP request and returns exit code 1.
- **TC-R4-B03 (Web Dashboard High Frequency Polling)**: Dashboard open in multiple browser tabs polling `GET /status` 10 times/second operates without CPU spikes or server crash.
- **TC-R4-B04 (Daemon Crash Auto-Recovery)**: Launchd service restarts daemon automatically upon unexpected crash and restores queue state from persistent disk state.
- **TC-R4-B05 (CLI Missing Dependency Environment)**: Running CLI tool in stripped environment missing standard environment variables resolves binary paths deterministically.

#### Feature R5: Extension UI Boundaries
- **TC-R5-B01 (Non-HTTP Webpage Popup State)**: Opening popup UI on `chrome://extensions` or `about:blank` disables page-specific actions ("Capture Article", "Hide Element") gracefully.
- **TC-R5-B02 (Storage Quota Limit Defense)**: When `chrome.storage.local` nears storage limits, queue items purge older completed logs to prevent storage save failures.
- **TC-R5-B03 (Rapid Button Click Spamming)**: Fast double-clicking 1-click popup buttons prevents duplicate API requests via button debouncing and loading state locks.
- **TC-R5-B04 (Invalid Custom Adapter Selector)**: Entering invalid CSS selector syntax in Options Page adapters editor highlights syntax error before saving.
- **TC-R5-B05 (MV3 Service Worker Invalidation & Wakeup)**: Background service worker wakes up from idle state cleanly when triggered by extension alarm or message without losing active storage state.

---

### 4.3 Tier 3: Cross-Feature Combinations (Pairwise Interaction Coverage)

| Combo ID | Primary Feature | Secondary Feature | Pairwise Interaction Workflow |
| :--- | :--- | :--- | :--- |
| **C-01** | Crawler (R1) | Document Compiler (R2) | Crawler scans category index -> Builds link queue -> Document Compiler extracts clean article text for each URL -> Emits individual `.docx`/`.md` files AND compiles single Master Handbook `.docx` with Table of Contents. |
| **C-02** | Extension Popup (R5) | Local Daemon (R4) -> Transcriber (R3) | User clicks "Transcribe Video" in Extension Popup -> Extension sends HTTP request to `http://127.0.0.1:8765/transcribe` -> Helper daemon queues job, invokes `yt-dlp` + `mlx-whisper` -> Generates timestamped + clean `.docx` files in `~/Documents/Video Transcripts/`. |
| **C-03** | Terminal CLI (R4) | Web Crawler (R1) -> Document Compiler (R2) | User runs `browser-shield crawl <url>` in terminal -> CLI communicates with daemon -> Crawler builds batch queue -> Document Compiler produces formatted handbook -> CLI prints live progress bar and completion summary. |
| **C-04** | Options Page (R5) | Content Extractor (R2) | User configures custom site adapter selector rule in Extension Options Page -> User captures page on target site -> Content Extractor applies custom selector override to extract main content block accurately. |
| **C-05** | Web Dashboard (R4) | Transcriber Queue (R3) -> Document Library (R4) | Video transcription progress updates live in Web Dashboard at `http://127.0.0.1:8765` -> Upon job completion, document link immediately appears in Web Dashboard Document Library view for download. |

---

### 4.4 Tier 4: Real-World Application Scenarios (5 Comprehensive Workflows)

#### Scenario 1: Deep Tech Research Archiving Campaign
- **User Action**: User visits a multi-part technical blog category page (`https://techblog.example/category/architecture`).
- **Workflow Steps**:
  1. User opens Extension Popup and clicks "Crawl Site".
  2. Crawler scans category index and discovers 12 article links.
  3. User reviews editable queue in Options Page and removes 2 irrelevant links.
  4. User clicks "Process Batch".
  5. System extracts article content, cleans inline code blocks, and downloads 10 `.docx` + 10 `.md` files into `~/Downloads/Website Captures/`.
  6. System compiles all 10 articles into `Architecture_Handbook_Master.docx` with Title Page and Table of Contents.
- **Verification Criteria**: Confirm 10 `.md` files, 10 `.docx` files, and 1 Master `.docx` file exist in target directory; verify ToC matches chapter titles.

#### Scenario 2: Multi-Video Lecture Course Batch Transcription
- **User Action**: User opens 4 tabs containing embedded video lectures on an LMS platform.
- **Workflow Steps**:
  1. User opens Extension Popup and selects "Scan Tabs for Videos".
  2. Extension detects video embeds across all open tabs and adds 4 videos to Transcriber Queue.
  3. Helper daemon processes queue sequentially using `yt-dlp` download and `mlx-whisper` transcription.
  4. Clean reading post-processor removes repetitive filler words and audio hallucination loops.
  5. System outputs 4 Timestamped `.docx` files and 4 Clean Reading `.docx` files into `~/Documents/Video Transcripts/`.
- **Verification Criteria**: Inspect output directory for 8 `.docx` files; confirm clean reading transcripts do not contain repeated filler words ("um", "uh").

#### Scenario 3: CLI Offline Documentation Mirroring
- **User Action**: Developer wants an offline reference guide for a tool.
- **Workflow Steps**:
  1. Developer runs `browser-shield crawl https://docs.tool.example/v1 --depth 2` in macOS Terminal.
  2. Daemon mirrors specified domain sections into structured offline folders.
  3. Developer navigates to `http://127.0.0.1:8765` on local Web Dashboard.
  4. Web Dashboard displays active crawl progress, completed pages count, and searchable offline document library.
- **Verification Criteria**: CLI prints successful exit code 0; Web Dashboard reflects 100% completion; offline folder structure matches original site hierarchy.

#### Scenario 4: Noise-Free Distraction-Free Article Reading & Capture
- **User Action**: User lands on a noisy news webpage with persistent sticky header, floating ads, and sidebars.
- **Workflow Steps**:
  1. User opens Extension Popup and clicks "Hide Element" to remove sticky banner.
  2. User selects sticky banner on page; element is hidden immediately.
  3. User clicks "Capture Article to Word" in Extension Popup.
  4. Engine extracts title, timestamp, author, and main body text while completely ignoring sidebars, ads, and comment section.
  5. File `News_Article_Clean.docx` is saved to `~/Downloads/Website Captures/`.
- **Verification Criteria**: Inspect `.docx` content; confirm zero ad or sidebar text present in output document.

#### Scenario 5: Hybrid Batch Research & Video Summary Session
- **User Action**: User conducts comprehensive research topic involving both text articles and video presentations.
- **Workflow Steps**:
  1. User inputs mixed list of article URLs and video URLs into Options Page Batch Queue Manager.
  2. System routes article URLs to Crawler/Document Compiler and video URLs to Video Transcriber.
  3. Document Compiler generates articles `.docx` files; Video Transcriber produces transcript `.docx` files.
  4. System combines text articles and video transcriptions into a unified `Comprehensive_Research_Handbook.docx`.
- **Verification Criteria**: Master Handbook `.docx` contains both captured article chapters and transcribed video speech chapters with intact timestamps.

---

## 5. Verification Commands & Execution Pipeline

To execute and verify the testing infrastructure for Browser Shield Ultimate Suite:

```bash
# 1. Run Core Engine Unit & Integration Tests (Vitest)
npm test

# 2. Compile Extension Bundles (Chrome MV3 & Safari Web Extension)
npm run build

# 3. Verify Compiled Build Artifacts
ls -la dist/chrome/manifest.json dist/chrome/content-script.js dist/chrome/background.js dist/chrome/popup.html dist/chrome/options.html
ls -la dist/safari/manifest.json dist/safari/content-script.js dist/safari/background.js dist/safari/popup.html dist/safari/options.html
```

---

## 6. Handoff & Compliance Checklist

- [x] Requirement mapping (R1 through R5) complete.
- [x] Opaque-box testing methodology defined.
- [x] Tier 1 feature coverage matrix populated (≥5 cases/feature).
- [x] Tier 2 boundary & corner cases matrix populated (≥5 cases/feature).
- [x] Tier 3 cross-feature combinations matrix created.
- [x] Tier 4 real-world application scenarios detailed (5 full workflows).
- [x] Test runner strategy evaluated and specified.
- [x] Output file artifact paths and verification rules documented.
