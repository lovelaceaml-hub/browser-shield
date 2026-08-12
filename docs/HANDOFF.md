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
- The first Sermon listing snapshot exposed 48 sermon pages. 31 have a complete four-file transcript set (timestamped Markdown + Word and clean-reading Markdown + Word), including [Faith and God’s Will — clean reading Word](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/Faith_and_God%E2%80%99s_Will_-_YouTube_Captions_-_Clean_Reading.docx).
- The batch report is [WATV Media Sermon YouTube Caption Batch Report](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/WATV_Media_Sermon_YouTube_Caption_Batch_Report.json). 17 pages reported no usable public English/Korean caption track; they remain candidates for the later caption-only yt-dlp retry or Whisper fallback.
- Focused verification: 6 offline transcript tests passed; the first live output was reopened from both Markdown and Word and contained the sermon text through the conclusion.

## Verification

Run the standalone tests with:

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 /Users/anthony/Projects/browser-shield/tests/emergency_archive.test.py
```

The existing `npm test` suite remains the extension regression check.
