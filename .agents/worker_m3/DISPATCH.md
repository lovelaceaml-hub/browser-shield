## 2026-08-07T20:25:00Z

Scope for Milestone M3: Terminal CLI & Local Web Dashboard:
1. Terminal CLI Executable (`bin/cli.js`):
   - Make executable (`#!/usr/bin/env node`) and wire up `bin` field in `package.json`.
   - Commands:
     - `browser-shield crawl <url> [--mode=category|tab|archiver] [--depth=N]` -> sends crawl job to helper daemon / core engine
     - `browser-shield transcribe <url> [--language=code] [--audio-only]` -> sends transcribe job to helper daemon
     - `browser-shield capture <url> [--output=dir]` -> captures article to .docx / .md
     - `browser-shield daemon [start|stop|status]` -> checks/manages helper daemon at http://127.0.0.1:8765
     - `browser-shield --help` / `-h` -> displays formatted help text with command list and examples
2. Local Web Dashboard (`apps/helper-daemon/static/` or `apps/web-dashboard/` served by daemon on `http://127.0.0.1:8765/`):
   - Interactive Single-Page Web Dashboard displaying:
     - Crawl Queue Manager (active jobs, status badges, cancel/clear)
     - Video Transcriber Queue Manager & Live Status (progress, dual transcript downloads)
     - Document Library (grid/list of generated `.docx` and `.md` files, 1-click "Open in Finder" calling `/open?file=...`)
3. Integration & Unit Tests (`tests/cli_dashboard.test.ts`):
   - Verify CLI command argument parsing, `--help` output, daemon IPC integration, and dashboard static file serving / API responses.
