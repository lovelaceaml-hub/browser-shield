# Browser Shield handoff

## Current state

2026-12-09: Cleanup on branch `cleanup/2026-12-09`. The 2026-12-04 `.agents` cleanup had deleted the three M2.2 stress scripts that `tests/empirical_harness_m2_2.test.ts` runs, so `npm test` failed 3 tests on main; they now live in `tests/stress/` with repo-relative imports. The Master Volume Word builder now strips XML-illegal control characters, so a page title with one (for example a vertical tab) no longer makes `/capture` fail with a 500. Unused imports and dead locals removed. Results in a cloud container: `npm test` 78 of 78 when `example.com` resolves (73 of 78 without outside DNS: the 5 daemon `/capture` tests need the public-URL check to resolve the host); all five Python test files pass. The two 2026-10-11 daemon stress failures did not reproduce.

2026-11-04: Repo review and fixes on branch `review/2026-11-03` (see [the review](reviews/2026-11-03-review.md)). Fixed: the reddit.com to old.reddit.com redirect loop; switching a site off (or Redirects off) now really stops redirects and privacy patches there; presets keep global settings they do not list; the options page no longer treats monitor titles as HTML; a network error during the YouTube caption check now pauses the sermon instead of starting a Whisper download; the helper's `/transcribe` only accepts public web addresses; type checking passes (`npm run typecheck`). Open: two helper-daemon tests (hostile Origin check and `/capture`) fail in cloud containers without outside DNS, on main as well; the two 2026-10-11 daemon stress failures are still open.

Cloud archive: built (PR #2, 2026-10-05) but not live. The daily schedule in `archive-watv.yml` stays skipped until Anthony sets the repo variable `ARCHIVE_CLOUD_ENABLED`; see [CLOUD-ARCHIVE.md](CLOUD-ARCHIVE.md) for the secrets, probe and seed steps. `refresh-docx.yml` is manual only. Neither workflow runs tests.

2026-10-11: Moved the video **Toggle Native Controls** button from the top-right to the top-left (8 px inset). Reload Browser Shield in Chrome and refresh video pages to use the rebuilt bundle. Verification: extension build passed; isolated Chrome checks at 1280 px and 390 px confirmed top-left placement, controls on/off, keyboard activation, and accessible top-right close button. The full extension suite passed 71 of 73 tests; two helper-daemon concurrency stress checks also failed on a serial rerun and are outside this CSS placement change.

The rebuild remains on the approved [plan](PLAN-1-browser-shield-rebuild.md). Section 2 has not
started: the Section 1 reboot confirmation and final reviews are still pending.

An emergency, standalone public-site archiver is running separately so Anthony can receive
material now. It is not the Section 2 crawler platform and does not use or change
`packages/core/src/crawler/`.

## Emergency archive

- Tool: `tools/emergency_archive.py`
- Outputs: `~/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Automation/Browser Shield/<site>/`
- Durable SQLite checkpoints, logs, and JSON reports: `~/Library/Application Support/Browser Shield/`
- First output pairs were verified for `ahnsahnghong.com` and `jerusalemmother.com`.

On 2026-08-11, the temporary archiver's per-page Word output was corrected: each document is
now a clean article (title, source, capture date, and article content), not a one-article
handbook. The offline `--refresh-docx` command rebuilds existing Word files from their saved
Markdown without revisiting any site. It also removes leaked MediaWiki title wrappers such as
`<span class="mw-page-title-main">Worship</span>` and renames the Markdown/Word pair to the
clean title plus its stable source hash, updating the SQLite manifest in the same transaction.

Completed emergency archives: Ahnsahnghong (145 pages), Jerusalem Mother (196), Church of God Wiki
(412), and static/sitemap-backed watvmedia (50). Watvmedia's JavaScript-only pages 2+ remain
deferred to the planned tab-driven workflow. The watv.org Truth and Faith-Life sitemap adapter
was corrected on 2026-08-11 to follow the site's current `bible_word` and `faith_life` sitemap
paths; those two archives are the remaining live jobs.

The one-time background job honors robots.txt, a two-second host delay with jitter, public HTTP(S)-only requests,
and retries. `watv.org` truth and faith-life run through a single job to preserve that shared
host limit. JavaScript-only watvmedia pages beyond the static/sitemap-backed material remain
deferred to the planned browser-tab workflow.

## WATV Media sermon transcripts

- Tool: `tools/watvmedia_transcripts.py`
- Source order: public YouTube captions first (English, then Korean); no sermon video or audio is downloaded for this path.
- The live Sermon listing is now paginated and verified at 551 units. The catalog manifest is [WATV Media Sermon Catalog 551](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield/watvmedia.org/WATV_Media_Sermon_Catalog_551.json). It records 31 public-caption sets, 21 local-Whisper sets, and 499 currently unarchived entries.
- The caption batch report is [WATV Media Sermon YouTube Caption Batch Report](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield/watvmedia.org/WATV_Media_Sermon_YouTube_Caption_Batch_Report.json). The full 551-page detail crawl uses fresh sessions to avoid WATV's per-page cookie accumulation; YouTube then rate-limited the caption probe. The report explicitly marks the 499 unresolved entries as paused, not captionless.

### Polished manuscripts and no-caption fallback

- Manuscript formatter: `tools/watvmedia_manuscript.py`. It creates separate `*-Polished_Manuscript.md` and `.docx` files, retains the evidence transcript, removes ASR clutter, uses H2/H3 and bullets where the source supports them, and leaves the main speaker unlabeled. It never fabricates NIV wording: spoken Scripture is formatted as a bold-reference blockquote; a cited reference without spoken wording is marked transparently for later licensed NIV verification.
- Local fallback: `tools/watvmedia_whisper.py`. It downloads only temporary audio for sermons without public English/Korean captions, runs the cached local Whisper model, writes timestamped + clean-reading transcript pairs, then removes the temporary audio. 21 fallback sets are now complete; [The Shout of Joshua; Whisper clean reading](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield/watvmedia.org/The_Shout_of_Joshua_-_Whisper_Local_-_Clean_Reading.md) is the newest example.
- Polished output: 52 Markdown and 52 Word manuscripts are complete in the canonical folder, with clean titles, H2/H3 structure, bold-reference Scripture callouts, and exact ordered source-token preservation after approved lead-in cleanup. The model fails closed to the deterministic source pass on any invented, omitted, duplicated, or reordered teaching. The earlier legacy archive remains preserved at `My Drive/World Mission Society Church of God/Browser Shield/watvmedia.org`.
- Focused verification: 11 manuscript-formatting tests, 4 Whisper-fallback tests, 9 caption-archiver tests, Python syntax checks, all 52 source/manuscript identity and preservation checks, representative caption + Whisper Word render inspection, and the full extension suite (`npm test`: 69 tests passed). Independent `archive_review` confirmed the ordered-token guard and all 48 prior archive pairs; the rate-limit fallback guard was fixed before handoff.

## Verification

AGENTS.md ("Check your work") lists the checks. The 2026-10-17 full-suite approval rule was retired on 2026-11-25 (commit 9f6f64e): prefer focused checks; Anthony's direct request covers a full suite. From the project folder:

```sh
npm run build
npm run typecheck
npx vitest run tests/engine.test.ts    # one named test file
python3 tests/emergency_archive.test.py   # Mac: /Library/Frameworks/Python.framework/Versions/3.13/bin/python3
```

The Python tests and the helper daemon tests need the packages in `tools/requirements-cloud.txt` and `apps/helper-daemon/requirements.txt`.
