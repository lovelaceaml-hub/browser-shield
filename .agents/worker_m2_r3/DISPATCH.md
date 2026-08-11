# Dispatch for Worker M2 Iteration 3 (worker_m2_r3)

## Identity
- Role: teamwork_preview_worker
- Working directory: /Users/anthony/Projects/browser-shield/.agents/worker_m2_r3
- Task: Fix 4 Python Backend Defects for Milestone M2

## Files Owned
- `apps/macos-container/scripts/cleaner.py`
- `apps/macos-container/scripts/transcriber_pipeline.py`
- `apps/macos-container/scripts/build_master_volume.py`
- `apps/helper-daemon/`

## Requirements & Defects to Fix
1. `cleaner.py`: Greedy `.*` regexes in `HALLUCINATION_PATTERNS` -> replace with non-greedy line-bounded patterns so hallucination removal doesn't wipe remaining text.
2. `cleaner.py`: `"you know"` filler word over-stripping -> restrict filler word stripping to standalone disfluencies (e.g. `\b(um|uh|er|ah|hmm)\b`) so phrases like `"Do you know if..."` remain intact.
3. `transcriber_pipeline.py`: `duration: None` crash -> handle `duration` safely using `duration or 0` to prevent `TypeError`.
4. `build_master_volume.py`: Container HTML (`<div>`, `<article>`) paragraph flattening -> parse container children recursively so headings, paragraphs, lists, and tables render as proper Word elements.

## Mandatory Reading
- `/Users/anthony/Projects/browser-shield/.agents/ORIGINAL_REQUEST.md`
- `/Users/anthony/Projects/browser-shield/.agents/orchestrator/PROJECT.md`
- `/Users/anthony/Projects/browser-shield/.agents/orchestrator/GATE_STATUS.md`

## Verification
- Run unit/integration tests (`npm test` and any python test scripts). Ensure all tests pass with exit code 0.
- Document test results in `handoff.md`.
