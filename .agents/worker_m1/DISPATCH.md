## 2026-08-07T23:13:54Z

<USER_REQUEST>
You are Worker 1 (Core Crawler & Article Extractor Specialist).
Your working directory is `/Users/anthony/Projects/browser-shield/.agents/worker_m1/`.
Your task is to implement Milestone 1 (Core Crawler & Extraction Engine) for `browser-shield` at `/Users/anthony/Projects/browser-shield`.

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Context & Specifications to Read:
1. Read `/Users/anthony/Projects/browser-shield/.agents/ORIGINAL_REQUEST.md` (R1 & R2).
2. Read `/Users/anthony/Projects/browser-shield/.agents/orchestrator/PROJECT.md`.
3. Read Explorer 3 report at `/Users/anthony/Projects/browser-shield/.agents/explorer_3/handoff.md`.
4. Read Explorer 1 report at `/Users/anthony/Projects/browser-shield/.agents/explorer_1/handoff.md`.
5. Read skill at `/Users/anthony/Projects/.agents/skills/anthony-mac-environment/SKILL.md`.

Scope & Exclusive File Ownership:
You have exclusive write access to:
- `packages/settings/src/schema.ts`
- `packages/core/src/crawler/*`
- `packages/core/src/compiler/*`
- `packages/core/src/tools/capture.ts`
- `tests/crawler.test.ts`
- `tests/extractor.test.ts`

Detailed Tasks:
1. **Settings Schema Expansion (`packages/settings/src/schema.ts`)**:
   - Extend `StorageSchema` to store `crawlJobs`, `transcriptionJobs`, and `siteAdapters`.
   - Update default storage data structures.
2. **Web Crawler Engine (`packages/core/src/crawler/`)**:
   - `types.ts`: Define queue items (`CrawlItem`, `CrawlJob`), status (`pending`, `crawling`, `completed`, `failed`), and modes (`category`, `links`, `domain`).
   - `category-crawler.ts`: Mode 1 — category page scanning, link discovery (`a[href]`), duplicate/external filtering, and queue construction.
   - `link-scanner.ts`: Mode 2 — multi-tab scanner and DOM selection scanner.
   - `domain-archiver.ts`: Mode 3 — background domain archiver with depth control and visited URL set.
   - `queue.ts`: Queue state machine persisting to `chrome.storage.local`.
3. **Article Content Extraction & Document Compiler (`packages/core/src/compiler/`)**:
   - `extractor.ts`: Parse article title, domain, timestamp, main text, heading hierarchy (h1-h6), inline images, lists, and tables while stripping script, style, nav, footer, ads.
   - `markdown.ts`: Format article into clean GFM Markdown with YAML frontmatter.
4. **Tool Integration (`packages/core/src/tools/capture.ts`)**:
   - Update `capturePageContent()` to use the new extraction AST.
5. **Unit Tests**:
   - Create `tests/crawler.test.ts` and `tests/extractor.test.ts` verifying all 3 crawler modes, queue state transitions, and DOM extraction.
6. **Verification & Build**:
   - Run tests using `npm_config_cache=/tmp/npm-cache npm test`.
   - Run build using `npm_config_cache=/tmp/npm-cache npm run build`.
   - Write handoff report to `/Users/anthony/Projects/browser-shield/.agents/worker_m1/handoff.md`.
   - Send message to parent (`3dfe07ea-4690-4831-b5f1-fa2dce4cc829`) when completed.
</USER_REQUEST>
