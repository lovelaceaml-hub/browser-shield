## 2026-08-07T20:00:56Z

You are Worker M2 Generation 2 (Mac Helper Daemon & Python Backend Specialist).
Your working directory is `/Users/anthony/Projects/browser-shield/.agents/worker_m2_gen2/`.
Your task is to implement Milestone 2 (Mac Helper Daemon & Python Backend Suite) for `browser-shield` at `/Users/anthony/Projects/browser-shield`.

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Context & Specifications to Read:
1. Read `/Users/anthony/Projects/browser-shield/.agents/ORIGINAL_REQUEST.md` (R3 & R4 requirements).
2. Read `/Users/anthony/Projects/browser-shield/.agents/orchestrator/PROJECT.md`.
3. Read Explorer 2 handoff report at `/Users/anthony/Projects/browser-shield/.agents/explorer_2/handoff.md`.
4. Read Explorer 3 handoff report at `/Users/anthony/Projects/browser-shield/.agents/explorer_3/handoff.md`.
5. Read skills at `/Users/anthony/Projects/.agents/skills/anthony-mac-environment/SKILL.md` and `/Users/anthony/Projects/.agents/skills/docx-reports/SKILL.md`.

Scope & Exclusive File Ownership:
You have exclusive write access to:
- `apps/helper-daemon/*`
- `apps/macos-container/scripts/*`
- `packages/daemon/*`
- `tests/daemon.test.ts`

Detailed Tasks:
1. **Mac Helper Daemon (`apps/helper-daemon/server.py` or Node HTTP server)**:
   - Run HTTP server on `http://127.0.0.1:8765`.
   - Implement routes: `GET /status`, `POST /transcribe`, `POST /crawl`, `POST /capture`, `POST /compile`, `GET /jobs`, `GET /jobs/:id`, `GET /documents`, `GET /open`.
   - Host header verification (`127.0.0.1`, `localhost`).
   - Create LaunchAgent plist `apps/helper-daemon/com.anthony.browser-shield.helper.plist` and installer script `apps/helper-daemon/install_daemon.sh`.
2. **Python Video Transcriber Pipeline (`apps/macos-container/scripts/`)**:
   - `transcriber_pipeline.py`: Download via `yt-dlp`, transcribe via `mlx-whisper` (or `whisper` fallback).
   - `cleaner.py`: Strip Whisper hallucination loops (repeated sentences, "Thank you for watching"), filler words ("um", "uh", "you know"), merge into clean reading paragraphs.
   - Output to `~/Documents/Video Transcripts/`:
     - `<title>_timestamped.docx` (with `[HH:MM:SS]` timecodes)
     - `<title>_clean.docx` & `<title>_clean.md`
3. **Python Master Volume Handbook Compiler (`apps/macos-container/scripts/build_master_volume.py`)**:
   - Uses `python-docx` 1.2.0 to compile single articles and multi-article Master Volume handbooks into `~/Downloads/Website Captures/`.
   - Features Title Page, native Word Table of Contents field (`{ TOC \o "1-3" \h \z \u }`), Executive Summary metadata table, and chapter section breaks per article.
4. **Integration Tests (`tests/daemon.test.ts`)**:
   - Create tests checking daemon endpoints, response contracts, and docx compiler script execution.
5. **Verification & Build**:
   - Run tests using `npm_config_cache=/tmp/npm-cache npm test`.
   - Run build using `npm_config_cache=/tmp/npm-cache npm run build`.
   - Write handoff report to `/Users/anthony/Projects/browser-shield/.agents/worker_m2_gen2/handoff.md`.
   - Send message to parent (`3dfe07ea-4690-4831-b5f1-fa2dce4cc829`) when completed.
