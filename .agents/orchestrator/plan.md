# Browser Shield Ultimate Suite Expansion Plan

## Objective
Expand `browser-shield` (`/Users/anthony/Projects/browser-shield`) into the Browser Shield Ultimate Suite, implementing R1 through R5 and satisfying all acceptance criteria in `ORIGINAL_REQUEST.md`.

## Governance & Architecture Pattern
- **Pattern**: Project Pattern (Orchestrator -> Sub-orchestrators / Specialist Subagents)
- **Dual Track**: Implementation Track + Independent E2E Testing Track
- **Quality Gates**:
  1. Build & Unit Tests Pass
  2. 2/2 Reviewer Approvals
  3. 2/2 Challenger Verification
  4. 1/1 Forensic Auditor CLEAN Verdict (Binary Veto)

## Milestone Roadmap (Preliminary, pending Step 0 Survey)
1. **Milestone 0: Technical Survey & Baseline Architecture**
   - Survey existing codebase, structure, tools, extension setup (MV3 / Safari), CLI, and testing harness.
   - Establish initial E2E testing framework and infrastructure.
2. **Milestone 1 (R1): Web Crawler & Batch Capture Engine**
   - Category & Site Crawler with recursive scanning and editable queue.
   - Multi-Tab / Link Scanner for 1-click batch download.
   - Background Domain Archiver for structured offline document mirroring.
3. **Milestone 2 (R2): Document Compiler & Output Formatter (Website-to-Word)**
   - Article content extraction (title, domain, timestamp, main text, headings, images).
   - Individual `.docx` / Markdown output to `~/Downloads/Website Captures/`.
   - Compiled Master Volume / Handbook `.docx` with Title Page, TOC, and chapters.
4. **Milestone 3 (R3): Video Transcriber Suite**
   - Video embed auto-detection (YouTube, Vimeo, LMS sites).
   - Multi-video batch queue processing.
   - Helper integration for `yt-dlp` download and `mlx-whisper` transcription.
   - Dual transcript outputs (timestamped + clean reading `.docx`) in `~/Documents/Video Transcripts/`.
5. **Milestone 4 (R4): Mac Helper Daemon, Terminal CLI & Local Web Dashboard**
   - Mac helper daemon listening on `http://127.0.0.1:8765` with `launchd` plist setup.
   - `browser-shield` CLI (`crawl`, `transcribe`, `capture`, `--help`).
   - Web Dashboard at `http://127.0.0.1:8765` (queue, transcription status, document library).
6. **Milestone 5 (R5): Extension UI Unification (Chrome & Safari)**
   - Chrome MV3 and Safari Web Extension popup updates (1-click actions).
   - Options Page updates (Queue Manager, Transcriber Queue Manager, Site Adapters Editor, Custom CSS/JS, Pattern Redirects).
7. **Milestone 6: E2E Integration, Hardening & GitHub Push**
   - Pass 100% E2E tests (Tiers 1-4).
   - Adversarial coverage hardening (Tier 5).
   - Clean build check (`npm run build`, `npm test`) & git push to `lovelaceaml-hub/browser-shield`.

## Next Steps
- Launch Step 0 Survey: 3 parallel Explorers + 1 E2E Testing Orchestrator/Explorer.
