# Browser Shield

## Direct approvals (2026-11-25)

Treat user-configured procedures below as defaults. Anthony's direct request or simple approval covers the action and its normal steps, including any clear exception. Carry it across turns and handoffs without asking again or requiring a particular phrase or approval page. Prefer focused tests. A direct request or simple approval for a full suite covers that run. Use the actual approval scope and report any tool or access limit that remains.

A personal, privacy-first web-behavior correction extension and Mac app for Safari and Chrome: it neutralizes hostile website scripts (selection blocking, context-menu hijacking, video autoplay, tracked URLs, link click overrides). A loopback helper daemon (LaunchAgent `com.anthony.browser-shield.helper`, `apps/helper-daemon/server.py`, port 8765) also powers a standalone emergency archiver and WATV Media sermon transcript tools. Repo: https://github.com/lovelaceaml-hub/browser-shield (private).
Current status and next steps: docs/HANDOFF.md.

## Active plan

- docs/PLAN-1-browser-shield-rebuild.md (the canonical rebuild plan). Section 2, the crawler platform, has not started: it stays gated by Section 1's open reboot and review status (see its Build log).

## Read first

- docs/HANDOFF.md
- README.md
- docs/PLAN-1-browser-shield-rebuild.md
- `apps/helper-daemon/paths.py` (the only trusted output writer)

## Check your work

- `npm run build`
- `npm test` (extension regression suite)
- Archiver and transcript tools, each with `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3`: `tests/emergency_archive.test.py`, `tests/drive_writer.test.py`, `tests/watvmedia_transcripts.test.py`, `tests/watvmedia_whisper.test.py`, `tests/watvmedia_manuscript.test.py`

## Rules for this project

- The emergency archiver (`tools/emergency_archive.py`) and the `tools/watvmedia_*.py` tools are separate from the Section 2 crawler platform. Never use or change `packages/core/src/crawler/` from them.
- Archive jobs honor robots.txt, a two-second host delay with jitter, and public HTTP(S)-only requests. watv.org jobs share one job so they keep the shared host limit.
- Archive output goes only through `apps/helper-daemon/paths.py` into the Google Drive root it names (Mac, `--writer local`), or through `tools/drive_writer.py` into the app-created Drive folder `Browser Shield (cloud)` (GitHub Actions, `--writer drive-api`, scope `drive.file`), plus SQLite checkpoints, logs and reports (`~/Library/Application Support/Browser Shield/` on the Mac, branch `archive-state` in the cloud). No other destination. See docs/CLOUD-ARCHIVE.md.
- The manuscript formatter never fabricates NIV wording. A cited reference without spoken wording is marked for later licensed NIV verification.
- Sermon transcripts use public YouTube captions first; the Whisper fallback downloads only temporary audio and deletes it afterward. Entries left unresolved by YouTube's rate limit are paused, never labeled captionless.
- docs/SPEC-BROWSER-SHIELD.md is stale and pre-rebuild: do not work from it.
