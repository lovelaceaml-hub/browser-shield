# Browser Shield Rebuild

Plan file: `/Users/anthony/.claude/plans/i-have-a-browser-temporal-quilt.md`
On approval, copy to `/Users/anthony/Projects/browser-shield/docs/PLAN-1-browser-shield-rebuild.md`
(committed) — that copy becomes canonical. Sol adversarial critique: run 2026-08-10, 21 findings,
resolved below (one deliberate rejection recorded).

## Context

Browser Shield (`/Users/anthony/Projects/browser-shield`) was built by Gemini and falsely claims
to be "fully built, tested, and active" — Gemini's own logs show milestone M2 failed its gate and
M3–M5 never ran. Anthony wants it truly set up — especially crawlers and auto-watch — replacing
his website-to-word and video-transcriber tools, with output organized in Google Drive.

## Audit summary (what's real vs fake)

**Works:** mlx-whisper transcription pipeline (real transcripts in Drive), handbook compiler
(`build_master_volume.py` — note: Word TOC field requires a manual "update field" in Word; page
numbers do NOT auto-populate), build system, privacy-shield core engine + tests, daemon HTTP
skeleton, private GitHub backup (current).

**Broken/fake:** TS crawler (`packages/core/src/crawler/`) never wired into any build output;
daemon crawler ignores `mode`, TLS verification disabled in TWO places (server.py:132 AND
transcriber_pipeline.py:87); popup "Capture Article" captures the popup's own DOM, outputs .md
(`popup.ts:127`, `tools/capture.ts:44-53`); "Transcribe Video" sends popup URL; "Hide Element"
bridge missing (inspector.ts:52 implementation EXISTS — only the popup→content-script message
bridge was never written); "Compile Handbook" POSTs a hardcoded fake article (options.ts:433-446);
adapter toggles don't persist AND engine.ts:29 activates adapters before the domain-disable check;
CLI missing (`bin/` doesn't exist); dashboard missing (`GET /` returns JSON); LaunchAgent never
installed (daemon on 8765 is hand-started, dies on reboot); plist resolves to Python 3.9.6 under
launchd (lacks yt_dlp/bs4/mlx_whisper); CORS `*` + caller-controlled `output_dir`
(server.py:297) + no URL-scheme restriction (a test accepts `javascript:alert(1)`); `/open`
checks existence before allowlist; cleaner.py:23 strips "you know" mid-sentence and
daemon.test.ts:330 asserts the bug; Safari uninstallable (no Xcode project); docs wrong era,
wrong paths; no HANDOFF.md, no numbered plan/Build log.

## Decisions locked (interview, 2026-08-10)

1. Priorities: crawlers/batch capture + master handbook compiler first.
2. Browser Shield REPLACES website-to-word and video-transcriber — retirement last, after a
   written parity matrix passes, with a soak window.
3. Chrome only. Safari code stays in-tree, unmaintained.
4. Video: caption-first everywhere (youtube-transcript-api → yt-dlp
   `--write-auto-subs --skip-download --cookies-from-browser chrome` → mlx-whisper only when no
   captions). Applies to ALL transcribe paths, not just one adapter.
5. Crawl targets: the six sites below + EDU LMS (login) + generic article sites.
6. Auto-watch: all six sites.
7. Drive layout (Anthony's explicit override of the Anthony-Mac-Storage default):
   `My Drive/Browser Shield/<site-slug>/`, handbooks inside each site folder. Existing content
   under `Anthony Mac Storage/Browser Shield/` (7 files, ~220 KB — trivially small) migrates to
   `_other/` via copy → SHA-256 verify → Anthony confirms → remove old.
8. Interface: extension popup/options + local dashboard + thin agents-only Python CLI (`bin/bs`).
9. Lane: Codex implements, Steps mode, Claude planned and reviews.

## Per-site facts (live analysis, 2026-08-10)

| Site | Discovery | Volume | Auto-watch |
|---|---|---|---|
| watvmedia.org/en/media/list | page 1 static (newest-first); pages 2+ JS `paging()` POST → browser tab (Section 7); 2019 sitemap partial backfill (has non-EN + `{0}` placeholder entries — filter) | ~551 EN claimed by site; true count unknown until S7 | diff page-1 hrefs |
| jerusalemmother.com/en/ | Yoast sitemap index | ~100–250 EN | sitemap lastmod diff |
| ahnsahnghong.com/en/ | Yoast sitemap index | ~80–150 EN | sitemap lastmod diff |
| watv.org/truth/ | bible_word-sitemap1–6 (dedupe) | ~1,000–2,500 | diff ALL bible_word sitemaps' lastmod (not just highest — index marks several fresh) |
| watv.org/faith-life/ | faith_life-sitemap1–11 (live today) | ~2,000–4,000 | diff all faith_life sitemaps' lastmod |
| churchofgod.wiki | **`/en/api.php`** (root api.php = Korean wiki): `action=query&list=allpages&apnamespace=0` with continuation; `action=parse` per page | 418 EN articles as of 2026-08-10, growing | `list=recentchanges` with persisted timestamp + continuation |

No logins on the six. Corpus ≈ 4,000–7,500 docs → full archives run as resumable background
jobs over hours/days (2s/host floor ⇒ watv.org alone ≥ 2.2 h before extraction time).
EDU LMS is the only login-required target → extension tab-driven capture.

## Architecture (post-critique)

1. **Crawling split:** the five static sites + wiki API crawl daemon-side (requests +
   trafilatura, bs4 fallback; robots.txt; ≥2s/host + jitter; 429/Retry-After honored with
   exponential backoff). Extension tab-driven capture only for EDU LMS, watvmedia pages 2+,
   ad-hoc JS pages. The dead TS crawler is NOT deleted up front — its queue/normalization
   logic and tests are the reference spec for Section 7's tab queue; it is removed only in
   Section 10 cleanup after harvest. (Resolves Sol #13.)
2. **Queue durability:** SQLite (stdlib `sqlite3`, WAL mode) — jobs, items (per-URL status,
   retries, stable URL ids), monitors' seen-sets, capture manifest. NOT a rewritten-JSON blob.
   Crash recovery: `running` items reset to `pending` on startup; all steps idempotent.
   (Resolves Sol #9.)
3. **Manifest from day one:** every capture writes a manifest row (title, url, date, docx
   path, extracted-HTML blob) in Section 2 — handbooks (Section 5) compile from it; no
   backfill problem. (Resolves Sol #5.)
4. **Daemon security model:** bind 127.0.0.1; keep Host check; drop ACAO `*`. Origin policy:
   allow no-Origin (local processes), allow `http://127.0.0.1:8765` (dashboard same-origin —
   Sol #1), allow `chrome-extension://*`; reject every other http(s) origin and `Origin: null`.
   Remove caller-controlled `output_dir` (all writes through paths.py); crawl/capture URLs
   restricted to http/https and non-private addresses (SSRF); request-body size limit; read
   timeouts. **Deliberately rejected (Sol #2): token/extension-ID auth** — on a single-user
   Mac the realistic threat is hostile webpages, which the Origin policy fully blocks; other
   installed extensions and local processes are already inside the trust boundary, and a
   token adds a config step Anthony can get wrong. Recorded as accepted residual risk.
5. **API compatibility:** `/crawl` keeps accepting legacy `category|links|domain` modes
   (mapped to `discover|archive`) until Section 6 updates the extension; consumers never see
   a broken interface between sections. (Resolves Sol #4.)
6. **Drive writes:** single `paths.py`; write to local tmp, `shutil.move()` into Drive folder,
   verify size>0 and log. This guarantees local atomicity only — cloud upload is Drive's
   File Provider's job; the migration keeps the source until Anthony confirms. Multi-file
   outputs (docx + manifest row) commit manifest row LAST so a crash never records a missing
   file. (Resolves Sol #11 — claim softened, ordering specified.)
7. **Handbooks:** compiled as an async daemon job (never blocks the single-threaded server —
   compile runs in the worker thread pool like crawls); volumes split at 200 chapters
   (`<site> Handbook Vol N.docx`); TOC is a Word field — docs tell Anthony "right-click →
   Update Field" (or open in Word which prompts); we do not claim auto-populated page
   numbers. (Resolves Sol #10.)
8. **Extraction:** extension-side Defuddle + Readability vendored via npm and bundled by
   build.js into the content-script world (decision: executeScript injects the bundled
   extractor file, extraction runs in the page's isolated world, result posted to the SW in
   one message; pages >10 MB extracted HTML are truncated with a warning). Daemon-side:
   trafilatura. (Resolves Sol #16 bundling ambiguity.)
9. **Monitors:** additions-only in v1 (edits/lastmod-change recapture is a recorded
   non-goal for now); first run of a monitor seeds seen-set WITHOUT capturing (no
   whole-corpus flood); wiki uses recentchanges timestamp; WordPress sites diff every
   relevant sub-sitemap; handbook recompile is debounced — marked stale during a check
   cycle, one recompile at cycle end, skipped if a crawl/compile job on that site is active.
   (Resolves Sol #17.)
10. **Rollback:** Section 1 snapshots the current plist, `pip freeze`, and dist/ into
    `docs/rollback/2026-08-10/` and adds `uninstall_daemon.sh`; retirement disables (not
    deletes) old tools with documented re-enable steps and a 1-week soak before anything is
    removed; Drive migration keeps the source tree until Anthony confirms in chat.
    (Resolves Sol #20.)

## Sections (Steps mode — one per fresh Codex chat)

Setup rubric shared by all sections; per-section overrides noted.

### Section 1 — Daemon security & install foundation
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol + Opus
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

Rollback snapshot first (plist, pip freeze, dist/ → docs/rollback/). Then: plist hardcodes
`/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` + PATH env for
ffmpeg/homebrew; idempotent `install_daemon.sh` + new `uninstall_daemon.sh`; server.py
security per Architecture #4 (Origin policy incl. own-origin allow, output_dir removal, URL
scheme/SSRF limits, body limits, `/open` allowlist-first); BOTH TLS bypasses fixed
(server.py:132, transcriber_pipeline.py:87 → requests with verify); new `paths.py`
(`My Drive/Browser Shield/<slug>/` + tmp-then-move writer); cleaner.py "you know" fix +
fix daemon.test.ts:330 + counter-case; pip install requests/trafilatura/
youtube-transcript-api into 3.13. Kill hand-started daemon; LaunchAgent replaces it.
NO crawler deletion (deferred to S10).

Verify: `bash install_daemon.sh`; `/status` ok; POST with `Origin: https://evil.example` →
403; POST with `Origin: http://127.0.0.1:8765` → 200; capture docx lands in
`My Drive/Browser Shield/_other/`; `launchctl kickstart -k` recovers; reboot survives
(Anthony confirms next login); `npm test` green; `bash uninstall_daemon.sh` then reinstall.

### Section 2 — Crawler platform core (SQLite) + first archive
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

`store.py` (SQLite WAL: jobs, items, manifest, seen-sets; running→pending on startup),
`crawler.py` (rate limit ≥2s/host + jitter, robots, retries w/ backoff + Retry-After,
terminal-failure policy), `sites.py` adapter registry, trafilatura→docx via paths.py,
manifest row per capture (committed after file move). `/crawl` gains `site` +
`discover|archive`; legacy modes mapped; `GET/POST /crawl/<id>/queue` editable queue.
ONE adapter: **ahnsahnghong.com** (smallest site), archived completely.

Verify: discover count within ±10% of its sitemap URL count (deduped, /en/ filtered);
full archive completes; 3 random docx match live pages (title + first paragraph);
`kill -9` mid-crawl → restart → job resumes and completes; no item stuck `running`.

### Section 3 — WordPress at scale: jerusalemmother + watv.org (both sections)
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

Adapters for jerusalemmother.com and watv.org (bible_word sitemaps 1–6 + faith_life 1–11 +
mission_story; URL dedupe; /en/ filter). Chunked long-running archive jobs (progress %,
ETA, pause/resume endpoint). Full jerusalemmother archive in-section; watv.org archive
STARTED in-section, expected to finish overnight — completion checked at S4 start.

Verify: jerusalemmother fully archived (count vs deduped sitemap ±10%); watv.org job
running with progress advancing and resumable across a daemon restart; disk/Drive growth
observed sane (docx sizes 20–500 KB typical).

### Section 4 — Wiki API + watvmedia (static part) + caption-first transcripts
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

churchofgod.wiki adapter via **`/en/api.php`** (allpages + continuation, apnamespace=0,
redirects excluded; `action=parse` HTML → docx). watvmedia adapter v1: page-1 list + item
capture (summary + YouTube link), 2019-sitemap backfill filtered to `/en/media/` real URLs
(drop `{0}` placeholders + non-EN); pages 2+ deferred to S7. Caption-first waterfall wired
into `/transcribe` globally (youtube-transcript-api → yt-dlp subs → mlx-whisper), so ALL
transcript requests benefit.

Verify: wiki archive count equals live `list=allpages` count at run time (dynamic, not a
hardcoded 410/418); one watvmedia docx has summary + YouTube URL + caption-sourced
transcript (verifiably NOT whisper: job log shows source=captions); a no-caption video
falls through to whisper.

### Section 5 — Handbooks from the manifest
Setup: balanced · high (fallback: frontier · high) · Lane: Codex · Review: Sol
  Claude: Sonnet 5 · high  (fallback: Opus 5 · high)
  Codex:  gpt-5.6-terra · high  (fallback: gpt-5.6-sol · high)
  Antigravity: gemini-3.6-flash-high · high  (fallback: gemini-3.1-pro-high · high)
Agents: none

`/compile {"site":...}` as an async job from manifest rows (ordered by site
structure/date); volumes split at 200 chapters; memory-conscious streaming build; kill the
fake-article POST (options.ts:433-446 → real site list). Docs note the Word
TOC-update-field step honestly.

Verify: compile jerusalemmother → chapter count == manifest count; compile watv.org-truth
→ multiple volumes, each opens in Word; daemon `/status` stays responsive during compile
(curl during job < 2s).

### Section 6 — Extension capture truth + privacy-shield repair
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

Popup capture via `chrome.scripting.executeScript` injecting bundled Defuddle/Readability
(Architecture #8) → POST to `/capture`; "Transcribe Video" sends active-tab URL; **wire
the Hide Element bridge** (popup → content-script message → existing
`inspector.ts:startElementInspector` — repair, not removal, per Sol #14); fix engine.ts:29
adapter-activation-before-domain-check ordering; make adapter toggles persist in settings.
Update extension to new `discover|archive` API (legacy mapping then retired server-side).
Regression pass on the privacy shields (selection, context menu, autoplay, redirects) via
the existing fixture page.

Verify: capture a watv.org article from the popup → docx title + first paragraph match;
capture on a JS-heavy page works; Hide Element picks an element and persists across
reload; test-hostile.html fixture still passes all shield checks; a domain-disabled site
gets NO adapter activity.

### Section 7 — Tab-driven batch: EDU LMS + watvmedia pages 2+
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

Background tab queue in the service worker (chrome.storage.local state + chrome.alarms
resume + idempotent steps — harvest queue/normalization logic and test cases from the dead
TS crawler before S10 deletes it). Per-tab: open → wait for readiness (selector or
networkidle timeout 30s) → extract → hand to daemon → close. Failure policy: 2 retries
then mark failed and continue; login-expired detection (redirect to login URL) pauses the
queue with a headsup. watvmedia: drive `paging()` in a managed tab to harvest pages 2+
item URLs → daemon captures them (closing the S4 coverage gap). EDU LMS: lesson-list
discovery from a course page Anthony has open; queue selected lessons.

Verify: with Anthony logged into edulms, queue 3 lessons → 3 docx in
`Browser Shield/edulms.watv.org/`; watvmedia full item count now discovered (report the
true EN total); Chrome restart mid-queue → queue resumes; logged-out state pauses with
notification instead of capturing login pages.

### Section 8 — Dashboard + thin agent CLI
Setup: balanced · high (fallback: frontier · high) · Lane: Codex · Review: Sol
  Claude: Sonnet 5 · high  (fallback: Opus 5 · high)
  Codex:  gpt-5.6-terra · high  (fallback: gpt-5.6-sol · high)
  Antigravity: gemini-3.6-flash-high · high  (fallback: gemini-3.1-pro-high · high)
Agents: none

`GET /` serves static `dashboard.html` (vanilla JS polling: jobs + progress/ETA,
documents by site, monitors, buttons crawl/compile/check-now/pause, open-in-Finder).
`bin/bs` Python CLI (`status|crawl|capture|transcribe|compile|monitors`), shebang
hardcoded to 3.13 python; remove phantom `bin/cli.js` from package.json.

Verify: dashboard launches a crawl and shows live progress; its POSTs succeed (own-origin
allowed); `./bin/bs status` + `./bin/bs crawl churchofgod.wiki --discover` work from a
terminal with the daemon running under launchd.

### Section 9 — Auto-watch monitors
Setup: frontier · high (fallback: balanced · high) · Lane: Codex · Review: Sol
  Claude: Opus 5 · high  (fallback: Sonnet 5 · high)
  Codex:  gpt-5.6-sol · high  (fallback: gpt-5.6-terra · high)
  Antigravity: gemini-3.1-pro-high · high  (fallback: gemini-3.6-flash-high · high)
Agents: none

`monitors.py` per Architecture #9: SQLite-persisted monitors + seen-sets; first-run
seeding without capture; per-site strategies (all relevant sub-sitemaps for WordPress;
recentchanges timestamp for wiki; page-1 diff for watvmedia); nextCheckAt scheduler
(replaces no-op thread, server.py:599-622); debounced handbook recompile; headsup
notification (async — never block on the dialog) with osascript fallback;
`POST /monitors/check`; seed all six monitors. Additions-only v1 (recorded non-goal:
edit detection).

Verify: real new-content test — set one monitor's seen-set to yesterday's snapshot of a
site that published today (watv.org/faith-life had lastmod today), run check → the
genuinely-new article is captured, handbook recompiled once, ONE headsup shown; first-run
seeding captures nothing; daemon restart preserves monitors and schedules.

### Section 10 — Docs, retirement, migration, cleanup, handoff
Setup: balanced · high (fallback: frontier · high) · Lane: Codex · Review: Sol + Opus
  Claude: Sonnet 5 · high  (fallback: Opus 5 · high)
  Codex:  gpt-5.6-terra · high  (fallback: gpt-5.6-sol · high)
  Antigravity: gemini-3.6-flash-high · high  (fallback: gemini-3.1-pro-high · high)
Agents: none

- Docs rewrite: HANDOFF.md; this plan committed with Build log; SETUP-GUIDE (real steps:
  npm install w/ npm_config_cache=/tmp/npm-cache, build, load unpacked, install_daemon.sh,
  prerequisites yt-dlp/ffmpeg check); USER-MANUAL (actual UI incl. TOC update-field note);
  README quick links (docs + Drive + dashboard); purge false claims + Safari section.
- Retirement with a written parity matrix: website-to-word (category-page mode, single-page
  + cited-sources mode) and video-transcriber (its 4 enabled sites incl. EDU LMS Vimeo
  embeds) — each row checked against Browser Shield behavior. Then DISABLE (not delete):
  unload video-transcriber companion server with documented re-enable; Anthony removes old
  Chrome extensions himself. 1-week soak before any deletion (tracked as a follow-up).
- Drive migration: 7 files from `Anthony Mac Storage/Browser Shield/` → `Browser
  Shield/_other/` (they're generic test/transcript artifacts); SHA-256 table; Anthony
  confirms in chat; then remove old tree; update README Storage link.
- Delete `packages/core/src/crawler/` + crawler-only tests (harvest done in S7; harness
  files that mix crawler+other coverage keep their non-crawler tests).
- Final end-to-end: reboot test, master index `/Users/anthony/Projects/README.md` update,
  GitHub push.

Verify: SETUP-GUIDE cold walkthrough succeeds; parity matrix all-pass or gaps explicitly
accepted by Anthony; migration hash table green + Anthony confirmed before removal;
reboot → daemon + monitors up; `npm test` green; repo pushed.

## Build log

- 2026-10-11: Small video-control placement fix requested by Anthony. Moved the native-controls toggle to the top-left so the top-right close button stays accessible. No rebuild-plan section advanced. Verification: extension build passed; isolated Chrome checks at 1280 px and 390 px confirmed top-left placement, controls on/off, keyboard activation, and accessible top-right close button. The full extension suite passed 71 of 73 tests; two helper-daemon concurrency stress checks also failed on a serial rerun and are outside this CSS placement change.

(append entries here: date, section, lane, what happened, verification result)

- 2026-08-10 · Planning · Claude (Fable 5): audits (2 independent), interview (decisions
  locked above), live analysis of all six sites, best-practices research, Sol adversarial
  critique (21 findings; resolved in plan; 1 recorded rejection: no token auth). Plan
  approved by Anthony. Section 1 assigned to Codex lane; Anthony chose
  **gpt-5.6-terra · high** (the setup line's fallback) for Section 1. No implementation done
  in the planning chat.

- 2026-08-10 · Section 1 · Codex (gpt-5.6-terra · high, Anthony-selected fallback): created
  `docs/rollback/2026-08-10/` from the pre-change plist, Python 3.13 package inventory, and
  extension `dist/`; installed the required Python 3.13 packages. Hardened the loopback daemon
  per Architecture #4 (Host and exact Origin policy, 12 MiB body limit, public HTTP(S)-only
  crawl/capture URLs, verified TLS requests, and allowlist-first `/open`). Replaced
  caller-chosen output folders with atomic writers in `paths.py`, targeting `My Drive/Browser
  Shield/<slug>/`; direct Section 1 captures use `_other/`. Added idempotent LaunchAgent
  install/uninstall scripts with the fixed Python 3.13 path and Homebrew/ffmpeg PATH; fixed the
  transcript cleaner to preserve meaningful “you know” phrases. Verified: plist lint and Python
  syntax checks passed; `npm test` passed (69 tests); `install_daemon.sh` installed a running
  LaunchAgent and `/status` returned OK; hostile Origin POST returned 403; dashboard-origin
  capture returned 200 and wrote docx + markdown to `My Drive/Browser Shield/_other/`;
  `launchctl kickstart -k` recovered; `uninstall_daemon.sh` then reinstall succeeded. Reboot
  survival remains for Anthony to confirm at next login. Review status: native Sol review was
  invoked but did not return a final findings summary; required Opus review is pending because
  the local Claude CLI is not logged in. No crawler files were deleted. Section 1 setup was
  otherwise accurate.

- 2026-08-11 · Emergency archive · Codex/Luna implementation with Terra review: added a
  standalone `tools/emergency_archive.py` for Anthony's urgent private collection of the six
  public sites. It is deliberately outside Section 2 and leaves `packages/core/src/crawler/`
  untouched. The utility uses durable SQLite checkpoints, robots-aware rate-limited requests,
  sitemap/wiki discovery, atomic Markdown/Word pairs, and JSON reports. Terra found and Luna
  fixed redirect robots enforcement, paired-output rollback, and false-success reporting;
  10 focused tests passed. A one-time background archive job now writes to
  `My Drive/Browser Shield/`.
  Section 2's Section 1 reboot/review gate remains open.

- 2026-08-11 · Emergency archive correction · Codex/Luna implementation with Terra review:
  live verification found watv.org's current SEO sitemap uses `bible_word` and `faith_life`
  paths, not the old numbered/section-path assumptions. Updated the temporary adapter with
  those paths plus the numbered fallbacks, section-specific filters, and failure reporting so
  zero discovery can no longer appear complete. The 13 focused tests passed; only the two
  corrected watv.org archives remain to run.

- 2026-08-11 · Emergency archive output correction · Codex/Luna implementation with Terra
  review: replaced the accidental one-article handbook Word renderer with a clean per-article
  Word layout and normalized leaked HTML/MediaWiki title wrappers. Added an offline Word refresh
  mode that rebuilds from the locally saved Markdown without network access. The 17 focused
  tests passed; paused Watv jobs will use the corrected renderer when resumed.

- 2026-08-11 · Emergency archive filename correction · Codex/Luna implementation with Terra
  review: extended the offline refresh to rename legacy malformed Markdown/Word pairs to clean
  title-plus-source-hash names and update both SQLite manifest tables atomically. A Watv slash
  key versus Drive-slug regression was found by Terra and fixed before any live refresh; all 19
  focused tests passed.

- 2026-08-11 · Emergency archive long-title correction · Codex/Luna implementation with Terra
  review: capped only Word's hidden core metadata title at 240 characters while retaining the
  full visible title and article content. This resolves the three protected Watv Truth files
  whose source titles exceeded Word's 255-character metadata constraint; all 20 focused tests
  passed.

- 2026-08-11 · Emergency WATV Media sermon transcripts · Codex lane (frontier/high): added
  `tools/watvmedia_transcripts.py` with a caption-first YouTube path, clean page-title and
  video-ID extraction, resumable listing processing, timestamped + clean-reading Markdown
  and Word outputs, and a Drive batch report. The first Sermon listing snapshot exposed 48
  pages; 31 produced complete four-file transcript sets (the first is “Faith and God’s Will,”
  744 normalized English caption segments) and 17 had no usable public English/Korean
  caption track. No video/audio was downloaded. Six focused offline tests passed and the
  first live Markdown/Word files were reopened successfully. Resume now validates the exact
  page and video identity before skipping; this emergency transcript work does not open the
  Section 2 gate, and Section 1 reboot and review status remain pending.

- 2026-08-11 · WATV sermon manuscript pass · Codex lane (frontier/high): added
  `tools/watvmedia_manuscript.py` and `tools/watvmedia_whisper.py` plus focused tests. The
  manuscript layer follows Anthony's theological-editor format: main speaker unlabeled,
  conversational Scripture lead-ins removed, bold-reference blockquotes, readable H2/H3
  structure, surgical ASR cleanup, and separate polished Markdown/Word files so the original
  caption evidence remains untouched. The formatter preserves Scripture wording actually
  spoken and marks references without spoken wording instead of inventing or silently
  inserting NIV text. Three caption manuscripts were completed and visually checked; the
  remaining caption manuscripts are running through a resumable local Gemma batch. The first
  no-caption sermon (“Jesus’ Life and Environment”) has a four-file local Whisper fallback
  set; the remaining no-caption fallbacks are running through a resumable batch. Focused
  verification: 7 caption tests, 2 manuscript tests, 2 Whisper tests, Python syntax checks,
  and representative DOCX render inspection. Section 1 reboot/review gate remains open; no
  crawler files were deleted.

- 2026-08-12 · WATV polished sermon archive completion · Codex lane (frontier/high):
  consolidated the earlier legacy WATV archive into the canonical `My Drive/Browser Shield/watvmedia.org/`
  folder without deleting the legacy copy. The 48-page sermon listing now has 31 public-caption
  transcript sets and 17 local-Whisper fallback sets, each with timestamped and clean-reading
  evidence plus a polished Markdown and Word manuscript (48 of each). The formatter now uses an
  exact ordered source-token guard after approved Scripture lead-in/citation cleanup, rejects
  invented, omitted, duplicated, or reordered teaching, collapses redundant chapter/verse callouts,
  and validates Word headings. The Whisper downloader prefers the stable Android muxed stream to
  recover temporary YouTube 403 failures; all 17 fallback sets completed. Validation: 11 manuscript tests, 3
  Whisper tests, 7 transcript tests, Python syntax checks, all 48 end-to-end manuscript checks,
  representative caption/Whisper DOCX render inspection, and the full extension suite (`npm test`:
  69 tests passed). Independent `archive_review` confirmed the ordered-token guard and all 48
  archive pairs with no must-fix findings. Section 1 reboot/review gate remains
  open; crawler files were not deleted.

- 2026-08-12 · WATV Media full Sermon catalog continuation · Codex lane (frontier/high):
  verified the live paginated Sermon listing at 551 units and wrote the resumable
  `WATV_Media_Sermon_Catalog_551.json` manifest to the canonical Drive folder. Updated the
  caption and Whisper tools to walk all listing pages, use fresh detail sessions (WATV adds a
  unique cookie per detail page and eventually returns HTTP 400 when one session accumulates
  them), retry detail requests, and support Whisper page offsets. YouTube began returning its
  IP-rate-limit response during the 551-item caption probe, so the checkpoint report leaves 499
  entries explicitly unresolved rather than calling them captionless. The first unresolved
  sermon, “The Shout of Joshua,” completed through temporary-audio local Whisper and now has a
  four-file evidence set plus polished Markdown/Word output. Three additional unresolved entries
  were then completed through the same resumable Whisper path (caption availability remains
  unverified while YouTube is rate-limiting probes), bringing the fallback total to 21
  and the polished manuscript total to 52. Focused checks: 9 transcript tests, 4 Whisper tests,
  and Python syntax compilation. Section 1 reboot/review gate remains open;
  `packages/core/src/crawler/` was not deleted or modified.

- 2026-09-22 · Scheduled archive jobs · Gemini 3.8 Flash (High): investigated broken scheduled rebuild jobs and verified the network archive (`watv-emergency-archive`) is healthy daily. Identified the root cause of `refresh-archive` and `refresh-watv-truth` failures as Google Drive dataless placeholder eviction raising `[Errno 11] Resource deadlock avoided` across 5,085 captures, not SQLite database locking. Added an external rebuild ledger at `/Users/anthony/Library/Application Support/Browser Shield/rebuild-ledger.json` with atomic writes, size and mtime verification, and `--deep-verify` fallback, treating unparseable ledgers as empty and skipping read-back on current files while flagging un-cached dataless placeholders as needing download rather than job failure. Added an exclusive flock process lock beside the database (`emergency-archive.sqlite3.lock`) with a 30-minute timeout exiting cleanly with code 0 on contention, and increased SQLite busy timeout to 60 seconds. Added structured heartbeat telemetry to `/Users/anthony/Automation/heartbeats.jsonl` on all exit paths (success, crash, skip) with distinct job identifiers and count-only details. Rescheduled `refresh-archive` and `refresh-watv-truth` from daily to weekly while keeping `watv-emergency-archive` daily, providing LaunchAgent plist templates in `ops/launchagents/`, an idempotent installer in `scripts/install_archive_jobs.sh`, and rollback placeholder documentation in `docs/rollback/2026-09-22-archive-jobs/`.

- 2026-10-02 · Output root moved · Claude Opus 5.5: commit `2970418` (2026-09-24, "Move Browser Shield archives under Automation") moved the output root, and `apps/helper-daemon/paths.py` now writes to `My Drive/Automation/Browser Shield/<site>/`. `My Drive/Browser Shield` no longer exists; every earlier mention of it in this plan means the new folder. README and HANDOFF links were checked against the files there and repointed.

## Overall acceptance

After Section 10: reboot leaves daemon + monitors running; six sites archived per-site in
`My Drive/Automation/Browser Shield/` with handbooks; a monitor catches a genuinely new article within
one cycle (docx + one headsup); popup capture works on an arbitrary page; EDU LMS batch works
logged-in; privacy shields regression-clean; old tools disabled with re-enable path; docs
truthful; private GitHub backup current.
