# Handoff Report — Challenger 2 (Empirical Challenge: Milestone M1)

**Author:** Challenger 2  
**Target Project:** `browser-shield` (`/Users/anthony/Projects/browser-shield`)  
**Working Directory:** `/Users/anthony/Projects/browser-shield/.agents/challenger_m1_2/`  
**Date:** 2026-08-07  

---

## Explicit Verdict: `REQUEST_CHANGES`

Empirical stress testing of Worker M1's Core Crawler & Article Extractor implementation revealed **4 specific bugs/defects** across queue state transitions, DOM noise stripping, HTML entity metadata decoding, and URL normalization. While the build script passes, the unit test suite fails when running empirical edge-case verification.

---

## 1. Observation

Direct empirical observations from executing build, existing tests, and the empirical stress harness `tests/empirical_harness_m1_2.test.ts`:

### 1.1 Command Execution Results
1. **Build Command**: `npm_config_cache=/tmp/npm-cache npm run build`
   - *Result*: Exit code 0 (PASSED). Output generated cleanly under `dist/chrome/` and `dist/safari/`.
2. **Test Command**: `npm_config_cache=/tmp/npm-cache npm test`
   - *Result*: Exit code 1 (FAILED with 3 failed tests in `tests/empirical_harness_m1_2.test.ts`).

### 1.2 Verbatim Errors & Empirical Bug Discoveries

#### Defect 1: Queue State Machine Stuck in `crawling` for Mixed Job Results
- **Location**: `packages/core/src/crawler/queue.ts:149-164`
- **Code**:
  ```typescript
  private recalculateJobStatus(job: CrawlJob): void {
    if (job.items.length === 0) return;

    const allCompleted = job.items.every((it) => it.status === 'completed');
    const allFailed = job.items.every((it) => it.status === 'failed');
    const anyCrawling = job.items.some((it) => it.status === 'crawling');
    const anyCompleted = job.items.some((it) => it.status === 'completed');

    if (allCompleted) {
      job.status = 'completed';
    } else if (allFailed) {
      job.status = 'failed';
    } else if (anyCrawling || anyCompleted) {
      job.status = 'crawling';
    }
  }
  ```
- **Empirical Test**: `handles high-concurrency item status updates cleanly without state corruption` in `tests/empirical_harness_m1_2.test.ts`
- **Verbatim Error**: `AssertionError: expected 'crawling' not to be 'crawling'`
- **Detail**: When a crawl job contains 20 items and 10 complete successfully while 10 fail (and 0 remain pending or crawling), `allCompleted` is `false`, `allFailed` is `false`, but `anyCompleted` is `true`. `recalculateJobStatus` sets `job.status` to `'crawling'`, causing the job to remain permanently stuck in `'crawling'` state even though no items are running.

#### Defect 2: DOM Noise Stripping Omits `<aside>` Tags, Leaking Sidebar Text into `mainText`
- **Location**: `packages/core/src/compiler/extractor.ts:51-71`
- **Code**: `NOISE_SELECTORS` contains `[role="complementary"]`, but does NOT contain `'aside'`.
- **Empirical Test**: `strips all standard and complex noise selectors in DOM mode` in `tests/empirical_harness_m1_2.test.ts`
- **Verbatim Error**: `AssertionError: expected 'Main Article Title\n\nMain paragraph ...' not to contain 'Complementary info'`
- **Detail**: In HTML5, sidebars, ad containers, and complementary text are standardly enclosed in `<aside>` tags. Without `'aside'` in `NOISE_SELECTORS`, text inside `<aside>` tags leaks directly into `article.mainText` and extracted AST paragraph nodes.

#### Defect 3: HTML Entities in Title and Meta Tags are Not Decoded
- **Location**: `packages/core/src/compiler/extractor.ts:143-182`, `349-361`
- **Code**: `doc.querySelector('meta[property="og:title"]')?.getAttribute('content')` retrieves raw attribute strings without HTML entity decoding.
- **Empirical Test**: `decodes HTML entities in extracted titles and metadata` in `tests/empirical_harness_m1_2.test.ts`
- **Verbatim Error**: `AssertionError: expected 'Title &amp; &quot;Special&quot; &#39;Quotes&#39;' to be 'Title & "Special" \'Quotes\''`
- **Detail**: Articles with HTML entities in `<meta>` tags (e.g. `og:title`, `author`, `description`) retain raw entity strings like `&amp;`, `&quot;`, `&eacute;`. When compiled to Markdown, these appear as unescaped HTML entities in YAML frontmatter.

#### Defect 4: `normalizeUrl` Returns Base URL for Whitespace-Only Href Strings
- **Location**: `packages/core/src/crawler/category-crawler.ts:5-28`
- **Code**:
  ```typescript
  export function normalizeUrl(href: string, baseUrl: string): string | null {
    if (!href) return null;
    const trimmed = href.trim();
    ...
    const resolved = new URL(trimmed, baseUrl);
    return resolved.href;
  }
  ```
- **Empirical Detail**: When `href` is `"   "`, `!href` evaluates to `false`. `trimmed` becomes `""`. `new URL("", baseUrl)` resolves to `baseUrl`. `normalizeUrl("   ", "https://example.com/blog")` returns `"https://example.com/blog"` instead of `null`.

---

## 2. Logic Chain

1. **Queue State Machine Failure**:
   - `CrawlQueue.recalculateJobStatus` assumes a job is either 100% completed, 100% failed, or actively crawling.
   - In real-world crawling scenarios, partial failures occur (e.g. 8 items succeeded, 2 items returned 404).
   - Because `anyCompleted` evaluates to `true`, the status falls back to `'crawling'`.
   - Result: Crawl jobs with mixed outcomes never terminate in the queue state machine.

2. **DOM Noise Leakage**:
   - `extractArticle` cleans noise using `NOISE_SELECTORS`.
   - `<aside>` is the standard semantic tag for auxiliary content.
   - Without `'aside'` in `NOISE_SELECTORS`, any webpage using `<aside>` leaks navigation, author bios, or ad text into the extracted article output.

3. **HTML Entity Pollution in Markdown**:
   - HTML documents commonly use entities (`&quot;`, `&amp;`, `&#39;`, `&eacute;`) in `<meta>` content attributes.
   - `extractArticle` copies `content` strings verbatim.
   - `compileToMarkdown` puts these raw strings directly into YAML frontmatter headers.
   - Result: Frontmatter and H1 headers contain ugly HTML entity strings instead of clean decoded characters.

4. **URL Normalization Edge Case**:
   - `if (!href)` only catches empty strings `""`, `null`, or `undefined`.
   - Non-empty whitespace strings `"   "` pass the check.
   - `URL("", baseUrl)` evaluates to `baseUrl`, causing anchors like `<a href="   ">` to be misidentified as valid article links to the category page itself.

---

## 3. Caveats

- **Build Validity**: The Vite build pipeline (`npm run build`) runs cleanly without TypeScript or bundler errors.
- **Node Environment**: Unit tests run in Node environment using Vitest. DOM parsing relies on global DOMParser / JSDOM environment in Vitest.
- **Worker Scope**: Worker M1 completed structural exports and module layout per `PROJECT.md`. The required fixes are isolated logic corrections in `queue.ts`, `extractor.ts`, and `category-crawler.ts`.

---

## 4. Conclusion

**Verdict: `REQUEST_CHANGES`**

Worker M1 must address the following 4 items before M1 can be approved:

1. **Fix Job Status Recalculation (`packages/core/src/crawler/queue.ts`)**:
   - Update `recalculateJobStatus` so that when no items are `'pending'` or `'crawling'`, the job transitions to `'completed'` (if at least one item completed) or `'failed'` (if all items failed).
2. **Add `'aside'` to Noise Selectors (`packages/core/src/compiler/extractor.ts`)**:
   - Add `'aside'` tag to `NOISE_SELECTORS` array to prevent sidebar/auxiliary content leakage.
3. **Decode HTML Entities in Metadata (`packages/core/src/compiler/extractor.ts`)**:
   - Unescape HTML entities (`&amp;`, `&quot;`, `&#39;`, `&lt;`, `&gt;`, named entities) in extracted `title`, `author`, and `excerpt`.
4. **Fix Whitespace Handling in `normalizeUrl` (`packages/core/src/crawler/category-crawler.ts`)**:
   - Change `if (!href)` to `if (!href || !href.trim()) return null;`.

---

## 5. Verification Method

To verify the required fixes:

1. **Run Unit & Empirical Stress Test Suite**:
   ```bash
   npm_config_cache=/tmp/npm-cache npm test
   ```
   *Required Output*: All 41 tests (including `tests/empirical_harness_m1_2.test.ts`) must pass with 0 failures.

2. **Run Bundle Build**:
   ```bash
   npm_config_cache=/tmp/npm-cache npm run build
   ```
   *Required Output*: Exit code 0, compiling `dist/chrome` and `dist/safari`.
