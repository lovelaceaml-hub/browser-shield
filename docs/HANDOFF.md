# Browser Shield handoff

## Current state

The rebuild remains on the approved [plan](PLAN-1-browser-shield-rebuild.md). Section 2 has not
started: the Section 1 reboot confirmation and final reviews are still pending.

An emergency, standalone public-site archiver is running separately so Anthony can receive
material now. It is not the Section 2 crawler platform and does not use or change
`packages/core/src/crawler/`.

## Emergency archive

- Tool: `tools/emergency_archive.py`
- Outputs: `~/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Browser Shield/<site>/`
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
- The first Sermon listing snapshot exposed 48 sermon pages. 31 have a public-caption four-file transcript set (timestamped Markdown + Word and clean-reading Markdown + Word), including [Faith and God’s Will — clean reading Word](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/Faith_and_God%E2%80%99s_Will_-_YouTube_Captions_-_Clean_Reading.docx); the remaining 17 now have the same four-file set from local Whisper fallback.
- The caption batch report is [WATV Media Sermon YouTube Caption Batch Report](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/WATV_Media_Sermon_YouTube_Caption_Batch_Report.json). 17 pages reported no usable public English/Korean caption track.

### Polished manuscripts and no-caption fallback

- Manuscript formatter: `tools/watvmedia_manuscript.py`. It creates separate `*-Polished_Manuscript.md` and `.docx` files, retains the evidence transcript, removes ASR clutter, uses H2/H3 and bullets where the source supports them, and leaves the main speaker unlabeled. It never fabricates NIV wording: spoken Scripture is formatted as a bold-reference blockquote; a cited reference without spoken wording is marked transparently for later licensed NIV verification.
- Local fallback: `tools/watvmedia_whisper.py`. It downloads only temporary audio for sermons without public English/Korean captions, runs the cached local Whisper model, writes timestamped + clean-reading transcript pairs, then removes the temporary audio. All 17 fallback sets are complete; [Jesus’ Life and Environment — Whisper clean reading](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/Jesus%E2%80%99_Life_and_Environment_-_Whisper_Local_-_Clean_Reading.md) is the first example.
- Polished output: 48 Markdown and 48 Word manuscripts are complete in the canonical folder, with clean titles, H2/H3 structure, bold-reference Scripture callouts, and exact ordered source-token preservation after approved lead-in cleanup. The model fails closed to the deterministic source pass on any invented, omitted, duplicated, or reordered teaching. Final report: [WATV Media Sermon Polished Manuscript Final Report](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/WATV_Media_Sermon_Polished_Manuscript_Final_Report.json). The earlier legacy archive remains preserved at `My Drive/World Mission Society Church of God/Browser Shield/watvmedia.org`.
- Focused verification: 11 manuscript-formatting tests, 3 Whisper-fallback tests, 7 caption-archiver tests, Python syntax checks, all 48 source/manuscript identity and preservation checks, representative caption + Whisper Word render inspection, and the full extension suite (`npm test`: 69 tests passed). Independent `archive_review` confirmed the ordered-token guard and all 48 archive pairs with no must-fix findings.

## Verification

Run the standalone tests with:

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 /Users/anthony/Projects/browser-shield/tests/emergency_archive.test.py
```

The existing `npm test` suite remains the extension regression check.
