## 2026-08-07T23:24:45Z
Task: Fix the 5 defects identified by Challenger 1 in Milestone 1 (Core Crawler & Extraction Engine) for `browser-shield` at `/Users/anthony/Projects/browser-shield`.

Defects to Remediate:
1. Whitespace Href Normalization (`packages/core/src/crawler/category-crawler.ts`):
   `normalizeUrl(href)` must return `null` if `href.trim() === ''` or if `href` is a javascript/mailto pseudo-protocol.
2. Category Link Selector Bleed (`packages/core/src/crawler/category-crawler.ts`):
   Update `extractCategoryLinks`: loop through priority selectors (`article a[href]`, `main a[href]`, `.content a[href]`, `.post-list a[href]`). If any high-priority content container returns links, stop and return those links — DO NOT fall back to matching global `a[href]` which pulls in nav/footer/privacy links.
3. Unescaped Metadata HTML Entities (`packages/core/src/compiler/extractor.ts`):
   Apply HTML entity decoding (`decodeHtmlEntities` or `stripHtmlTags`) to metadata extracted via regex in `extractArticleFromString` (e.g. `og:title`, `author`).
4. Unclosed HTML Tag Data Loss (`packages/core/src/compiler/extractor.ts`):
   Fix `tagRegex` or paragraph extraction in `extractArticleFromString` so unclosed `<p>` tags retain their body text.
5. Multi-Article Truncation (`packages/core/src/compiler/extractor.ts`):
   Improve container matching in `extractArticleFromString` so multiple `<article>` tags or container sections are parsed completely without premature truncation.

Verification Requirements:
1. Run standard unit tests: `npm_config_cache=/tmp/npm-cache npm test`.
2. Run Challenger 1 stress tests: `npm_config_cache=/tmp/npm-cache npx vitest run .agents/challenger_m1_1/stress-test.test.ts`. (ALL 8 stress tests MUST pass).
3. Run extension build: `npm_config_cache=/tmp/npm-cache npm run build`.
4. Write handoff report to `/Users/anthony/Projects/browser-shield/.agents/worker_m1_r2/handoff.md`.
5. Send message to parent (`3dfe07ea-4690-4831-b5f1-fa2dce4cc829`).

## 2026-08-07T23:27:02Z
From: parent (ef7c3b85-e3fc-4cb7-a5ca-9b4dc2610311)
Content: Challenger 2 has delivered findings at `/Users/anthony/Projects/browser-shield/.agents/challenger_m1_2/handoff.md` with an empirical test suite at `tests/empirical_harness_m1_2.test.ts`.

Please ensure your implementation fixes ALL defects from BOTH Challenger 1 and Challenger 2:
1. Whitespace Href Normalization: `normalizeUrl("   ")` must return `null`.
2. Category Link Selector Bleed: Priority selectors stop evaluation before global `a[href]`.
3. Unescaped Metadata HTML Entities: Decode `&amp;`, `&quot;`, `&#39;`, etc. in extracted metadata.
4. Unclosed HTML Tag Data Loss: Preserve text inside unclosed `<p>` tags in string parser.
5. Multi-Article Truncation: Do not truncate at first `</article>` when multiple exist.
6. Job Status Calculation (`packages/core/src/crawler/queue.ts`): When `pendingCount === 0` and `crawlingCount === 0`, update job status to `'failed'` if `failedCount > 0` and no items completed, or `'completed'`. Do not leave job stuck in `'crawling'`.
7. DOM Noise Stripping (`packages/core/src/compiler/extractor.ts`): Add `'aside'` to `NOISE_SELECTORS`.

