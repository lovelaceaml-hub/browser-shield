# Browser Shield

Shared defaults: `~/.claude/INSTRUCTIONS.md`

## Active plan

- docs/PLAN-1-browser-shield-rebuild.md (the canonical rebuild plan). Section 2, the crawler platform, has not started yet while Section 1's reboot and review items remain open (see its Build log).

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

- The emergency archiver (`tools/emergency_archive.py`) and the `tools/watvmedia_*.py` tools are separate from the Section 2 crawler platform; keep them decoupled from `packages/core/src/crawler/`.
- Archive jobs honor robots.txt, a two-second host delay with jitter, and public HTTP(S)-only requests. watv.org jobs share one job so they keep the shared host limit.
- Archive output goes through `apps/helper-daemon/paths.py` into the Google Drive root it names (Mac, `--writer local`), or through `tools/drive_writer.py` into the app-created Drive folder `Browser Shield (cloud)` (GitHub Actions, `--writer drive-api`, scope `drive.file`), plus SQLite checkpoints, logs and reports (`~/Library/Application Support/Browser Shield/` on the Mac, branch `archive-state` in the cloud). See docs/CLOUD-ARCHIVE.md.
- The manuscript formatter avoids fabricating NIV wording. A cited reference without spoken wording is marked for later licensed NIV verification.
- Sermon transcripts use public YouTube captions first; the Whisper fallback downloads temporary audio and deletes it afterward. Entries left unresolved by YouTube's rate limit are marked paused rather than captionless.
- docs/SPEC-BROWSER-SHIELD.md is a stale pre-rebuild spec; use the current rebuild plan instead.
