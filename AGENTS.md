# browser-shield: agent contract

## What this project is
Browser Shield is a personal, privacy-first web-behavior correction
extension and Mac app for Safari and Chrome. It restores browser
sovereignty by neutralizing hostile website scripts: selection blocking,
context menu hijacking, video autoplay, tracked URLs, and link click
overrides. (README.md:3)

## Canonical contract
This file is the canonical contract; the repository has no `CLAUDE.md`.
Read `docs/HANDOFF.md` and `README.md` first.

## Hard boundaries
- The Section 2 crawler platform (`packages/core/src/crawler/`) has not
  started; Section 2 remains gated by the Section 1 reboot and review
  status. (README.md:12; docs/HANDOFF.md:5-6)
- A separate, standalone emergency public-site archiver
  (`tools/emergency_archive.py`) runs independently for now. It is not the
  Section 2 crawler platform and does not use or change
  `packages/core/src/crawler/`. (docs/HANDOFF.md:8-10)
- The archiver's background jobs honor `robots.txt`, a two-second host
  delay with jitter, and public HTTP(S)-only requests. (docs/HANDOFF.md:32)
- The manuscript formatter never fabricates NIV wording; a cited reference
  without spoken wording is marked transparently for later licensed NIV
  verification. (docs/HANDOFF.md:46)
- Archive output is written only to the configured Google Drive storage
  path and to local SQLite checkpoints/logs; no other destination is
  documented. (docs/HANDOFF.md:15-16)

## Commands
- Build: `npm run build` runs `node build.js` (package.json)
- Extension tests: `npm test` runs `vitest run` (package.json)
- Standalone archiver tests:
  `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 /Users/anthony/Projects/browser-shield/tests/emergency_archive.test.py`
  (docs/HANDOFF.md:56)

## Where the docs are
- `README.md` Quick links (top of file)
- `docs/HANDOFF.md`
- Open plan (canonical): `docs/PLAN-1-browser-shield-rebuild.md`
  (README.md:7)
- `docs/SPEC-BROWSER-SHIELD.md` is stale, pre-rebuild (README.md:9)

## What not to do
- Do not use or change `packages/core/src/crawler/` from the emergency
  archiver tools; the two are separate systems. (docs/HANDOFF.md:9-10)
- Do not fabricate NIV wording in manuscript output. (docs/HANDOFF.md:46)
- Do not work from `docs/SPEC-BROWSER-SHIELD.md`; it is stale and
  pre-rebuild, superseded by the canonical rebuild plan. (README.md:7,9)
