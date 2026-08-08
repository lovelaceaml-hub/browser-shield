# Browser Shield Ultimate Suite — Context & Environment

## Context Overview
- **Target Project**: `browser-shield` (`/Users/anthony/Projects/browser-shield`)
- **Parent Conversation ID**: `3dfe07ea-4690-4831-b5f1-fa2dce4cc829`
- **Orchestrator Working Directory**: `/Users/anthony/Projects/browser-shield/.agents/orchestrator`
- **Original Request File**: `/Users/anthony/Projects/browser-shield/.agents/ORIGINAL_REQUEST.md`

## Standing Skills & Environment Facts (Mac Environment)
- Mandatory npx cache workaround applies if running npx (`npm_config_cache=/tmp/npm_cache npx ...` or `NPM_CONFIG_CACHE=/tmp/npm_cache npx ...`).
- Helper daemon port: `8765` (`http://127.0.0.1:8765`).
- External tools needed by helper daemon: `yt-dlp`, `mlx-whisper`, `python-docx` (1.2.0).
- Browser targets: Chrome MV3 and Safari Web Extension.
- Local output directories:
  - `~/Downloads/Website Captures/` (individual .docx / Markdown and compiled master volumes)
  - `~/Documents/Video Transcripts/` (timestamped + clean reading .docx transcripts)
- Remote GitHub repo: `lovelaceaml-hub/browser-shield`

## Subagent Working Directory Convention
- Explorers: `.agents/explorer_<1|2|3>/`
- Workers: `.agents/worker_<milestone>/`
- Reviewers: `.agents/reviewer_<milestone>_<1|2>/`
- Challengers: `.agents/challenger_<milestone>_<1|2>/`
- Auditor: `.agents/auditor_<milestone>/`
- E2E Test Track: `.agents/e2e_testing/`
