# Browser Shield

## Full-suite testing requires Anthony's explicit approval (2026-10-17)

This rule applies to every agent and project, including delegated agents, CI,
release wrappers and scheduled jobs. It supersedes any older instruction below
that says to run a full suite by default.

- Run a full repository or project test suite only when Anthony's current prompt
  explicitly requests full-suite testing, or after recommending the exact suite
  and receiving his explicit approval immediately before executing it.
- Approval covers only the named project, suite and run. A generic request to
  test, verify, finish, release or deploy is not approval for a full suite.
- Keep focused checks tied to the change: selected test files or cases, syntax,
  types, lint, guards and limited smoke checks. Do not recreate a full suite by
  splitting it into several supposedly focused commands.
- Full suites must not start automatically on pushes, pull-request updates,
  merges or schedules. In workflows, use a manual dispatch and an explicit
  `full_suite_approved` input that defaults to false. Agents may set it true only
  for the current user-authorized run; a release request alone does not qualify.
- Pass this rule and the precise approved scope to every helper. Before invoking
  a script, package command, deploy hook or workflow, inspect what it runs. Report
  focused evidence and any full suite left unrun without claiming a full pass.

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
