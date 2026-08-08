# Browser Shield Ultimate Suite — PROJECT.md

## Architecture
Browser Shield Ultimate Suite is a unified web sovereignty, crawler, document compiler, video transcriber, CLI, and privacy protection platform for macOS Safari and Chrome.

```
[Browser Extensions (Chrome MV3 & Safari)]  <--->  [Terminal CLI (`browser-shield`)]
       (Popup UI, Options Dashboard)                        (crawl, transcribe, capture)
                    │                                                  │
                    └────────────────────────┬─────────────────────────┘
                                             ▼
                          [Mac Helper Daemon (`127.0.0.1:8765`)]
                                             │
         ┌───────────────────────────────────┼───────────────────────────────────┐
         ▼                                   ▼                                   ▼
 [Web Crawler Engine]               [Video Transcriber Suite]           [Document Compiler Engine]
 (3 modes: Category,                (yt-dlp + mlx-whisper GPU           (Individual .docx & Master
  Multi-Tab, Archiver)               Dual Transcripts .docx/.md)         Handbook .docx with TOC)
         │                                   │                                   │
         ▼                                   ▼                                   ▼
 ~/Downloads/Website Captures/      ~/Documents/Video Transcripts/      ~/Downloads/Website Captures/
```

## Feature Inventory

| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| 1 | Category & Site Crawler | Recursively scan category pages, extract article links, build editable queue | M1 | R1 |
| 2 | Multi-Tab / Link Scanner | Scan open browser tabs or DOM selections into 1-click batch queue | M1 | R1 |
| 3 | Background Domain Archiver | Mirror specified domain sections into structured offline folders | M1 | R1 |
| 4 | Article Extraction Engine | Parse clean article content (title, domain, timestamp, main text, headings, images) | M1 | R2 |
| 5 | Per-Page Document Generator | Output individual `.docx` and Markdown files to `~/Downloads/Website Captures/` | M1 & M2 | R2 |
| 6 | Master Handbook Compiler | Compile batch articles into single `.docx` with Title Page, ToC, and chapters | M2 | R2 |
| 7 | Video Embed Auto-Detector | Detect YouTube, Vimeo, LMS video embeds across active webpage/tabs | M1 & M4 | R3 |
| 8 | Multi-Video Batch Queue | Queue and process video URLs sequentially | M1 & M2 | R3 |
| 9 | Mac Transcriber Pipeline | Local helper integration for `yt-dlp` download + `mlx-whisper` transcription | M2 | R3 |
| 10 | Dual Transcript Output | Timestamped `.docx` + Clean Reading `.docx`/`.md` in `~/Documents/Video Transcripts/` | M2 | R3 |
| 11 | Mac Helper Daemon & Plist | HTTP server on `http://127.0.0.1:8765` with `launchd` plist setup | M2 | R4 |
| 12 | Terminal CLI Executable | Shell CLI `browser-shield` supporting `crawl`, `transcribe`, `capture`, `daemon` | M3 | R4 |
| 13 | Local Web Dashboard | Interactive web app at `http://127.0.0.1:8765` (queue, status, doc library) | M3 | R4 |
| 14 | Popup UI Unification | 1-click actions: "Crawl Site", "Capture Article", "Transcribe Video", "Hide Element" | M4 | R5 |
| 15 | Options Page Unification | 5 interactive managers (Crawler Queue, Transcriber Queue, Adapters, CSS/JS, Redirects) | M4 | R5 |
| 16 | E2E Suite & Hardening | Pass 100% E2E test suite (Tiers 1-4) + Tier 5 coverage hardening & GitHub backup | M5 | Acceptance |

## Milestones

| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| M1 | Core Crawler & Extraction Engine | 3 Crawling modes, queue state machine, DOM content extractor, storage schema expansion | None | DONE |
| M2 | Mac Helper Daemon & Python Backend Suite | Mac helper daemon on 8765, launchd plist, yt-dlp + mlx-whisper dual transcriber, master docx compiler | M1 | IN_PROGRESS |
| M3 | Terminal CLI & Local Web Dashboard | `browser-shield` CLI binary, dashboard web app at http://127.0.0.1:8765 | M2 | PLANNED |
| M4 | Extension UI Unification (Chrome & Safari) | Popup quick actions, 5 Options Managers, background service worker IPC | M1, M2 | PLANNED |
| M5 | E2E Testing, Hardening & GitHub Push | Pass 100% E2E tests (Tiers 1-4), Tier 5 hardening, `npm run build`, `npm test`, push to `lovelaceaml-hub/browser-shield` | M1, M2, M3, M4 | PLANNED |

## Interface Contracts

### 1. Storage Schema (`packages/settings/src/schema.ts`)
- `crawlJobs`: Queue items `{ id, url, title, status: 'pending'|'crawling'|'completed'|'failed', mode, depth, addedAt }`
- `transcriptionJobs`: Queue items `{ id, url, title, status, progress, timestampedDocx, cleanDocx, addedAt }`
- `siteAdapters`: Config array `{ id, domainPattern, enabled, customSelectors: { article, remove } }`

### 2. Mac Helper Daemon API Contract (`http://127.0.0.1:8765`)
- `GET /status` -> `{ ok: true, version: "2.0.0", activeJobs: N }`
- `POST /transcribe` -> payload `{ url, audio_only, language }` -> returns `{ id, status }`
- `POST /crawl` -> payload `{ url, mode, depth }` -> returns `{ id, discovered_links }`
- `POST /capture` -> payload `{ article_json }` -> writes files to `~/Downloads/Website Captures/`
- `POST /compile` -> payload `{ articles_json }` -> compiles master volume `.docx`
- `GET /jobs` -> returns active/completed queue jobs
- `GET /documents` -> returns list of generated files
- `GET /open?file=<path>` -> reveals file in Finder

## Code Layout

```
browser-shield/
├── apps/
│   ├── helper-daemon/               # Mac Helper Daemon HTTP server & LaunchAgent setup
│   └── macos-container/
│       └── scripts/
│           ├── build_master_volume.py # python-docx Master Handbook compiler
│           ├── transcriber_pipeline.py# yt-dlp + mlx-whisper dual transcript generator
│           └── cleaner.py             # Whisper hallucination loop & filler word filter
├── bin/
│   └── cli.js                       # Terminal CLI executable (`browser-shield`)
├── packages/
│   ├── core/
│   │   ├── src/
│   │   │   ├── crawler/             # 3 Crawling modes & queue state machine
│   │   │   ├── compiler/            # Article extraction AST & Markdown compiler
│   │   │   ├── tools/               # capture.ts, transcribe.ts, video-detector.ts
│   │   │   └── engine.ts
│   ├── settings/
│   │   └── src/                     # Storage schema, precedence matcher, storage sync
│   └── ui/
│       ├── popup.*                  # Popup UI with 1-click action triggers
│       └── options.*                # Options Dashboard with 5 Manager tabs
├── extensions/
│   ├── chrome/                      # MV3 manifest, background.ts, content-script.ts
│   └── safari/                      # Safari Web Extension manifest & entry points
├── tests/                           # Vitest unit & integration test suite
├── TEST_INFRA.md                    # 4-tier E2E testing infrastructure guide
├── build.js                         # Vite build runner
└── package.json
```
