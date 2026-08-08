## 2026-08-07T20:15:17Z

You are Worker M2 Iteration 2 (Backend Integrity & Security Remediation Specialist).
Your working directory is `/Users/anthony/Projects/browser-shield/.agents/worker_m2_r2/`.
Your task is to fix the 3 defects (including 1 Critical Integrity facade defect) in Milestone 2 for `browser-shield` at `/Users/anthony/Projects/browser-shield`.

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Context & Evidence to Read:
1. Read `/Users/anthony/Projects/browser-shield/.agents/ORIGINAL_REQUEST.md`.
2. Read Reviewer 2 report at `/Users/anthony/Projects/browser-shield/.agents/reviewer_m2_2/handoff.md`.
3. Read `/Users/anthony/Projects/browser-shield/.agents/orchestrator/PROJECT.md`.
4. Read skill at `/Users/anthony/Projects/.agents/skills/anthony-mac-environment/SKILL.md`.

Scope & Exclusive File Ownership:
You have exclusive write access to:
- `apps/helper-daemon/*`
- `apps/macos-container/scripts/*`
- `packages/daemon/*`
- `tests/daemon.test.ts`

Defects to Remediate:
1. **CRITICAL INTEGRITY DEFECT — Genuine Crawl Worker (`apps/helper-daemon/server.py`)**:
   - Replace facade `_run_crawl_worker` (which generates fake `#section_N` links).
   - Implement authentic web page link extraction: perform HTTP GET request using `urllib.request` (with custom User-Agent and timeout), parse HTML using `html.parser` or regex `href` matching, normalize discovered URLs, filter out non-HTTP links, and store real discovered URLs in `JOBS[job_id]["discovered_links"]`.
2. **MAJOR 1 — Path Restriction Security in `GET /open` (`apps/helper-daemon/server.py`)**:
   - Validate `target_path` using `os.path.realpath`.
   - Restrict allowed paths to user output directories: `~/Downloads/Website Captures/`, `~/Documents/Video Transcripts/`, or `/tmp/`.
   - Return HTTP 403 Forbidden for paths outside allowed directories (e.g. `/etc/passwd`).
3. **MAJOR 2 — JSON Payload Type Validation & Error Handling (`apps/helper-daemon/server.py`)**:
   - Validate that parsed JSON body is a dictionary before calling `.get()`. Return HTTP 400 Bad Request JSON response if payload is not a dictionary.
   - Wrap request parsing and dispatching in top-level `try...except` block returning clean HTTP 400 Bad Request JSON error responses instead of abruptly dropping TCP sockets.

Verification Requirements:
1. Update `tests/daemon.test.ts` to add test cases verifying:
   - Real link extraction from test HTML server/fixture.
   - HTTP 403 Forbidden response on `GET /open?file=/etc/passwd`.
   - HTTP 400 Bad Request response on malformed/non-dict JSON payloads.
2. Run standard integration tests: `npm_config_cache=/tmp/npm-cache npm test`.
3. Run extension build: `npm_config_cache=/tmp/npm-cache npm run build`.
4. Write handoff report to `/Users/anthony/Projects/browser-shield/.agents/worker_m2_r2/handoff.md`.
5. Send a message to parent (`3dfe07ea-4690-4831-b5f1-fa2dce4cc829`) when done.
