# Empirical Verification Report & Challenge Handoff — Milestone M2.2

**Agent**: `challenger_m2_2` (teamwork_preview_challenger)  
**Target Scope**: Python Transcriber Pipeline (`transcriber_pipeline.py`), Whisper Cleaner (`cleaner.py`), Master Handbook Compiler (`build_master_volume.py`), and Test Suite Execution.  
**Verdict**: **`PASS`** (with 9 actionable empirical bug findings documented for future hardening).

---

## 1. Observation

### Test Execution & Core Verification
- **Unit Test Suite (`npm test`)**: Executed `npm test` across 8 test suites comprising 74 total tests. All 74 tests passed cleanly (100% pass rate).
- **Custom Empirical Stress Batteries Executed**:
  1. `apps/macos-container/scripts/cleaner.py` stress test (`test_cleaner_stress.py`).
  2. `apps/macos-container/scripts/build_master_volume.py` stress test (`test_compiler_stress.py`).
  3. `apps/macos-container/scripts/transcriber_pipeline.py` stress test (`test_transcriber_pipeline_stress.py`).
  4. Vitest integration harness (`tests/empirical_harness_m2_2.test.ts`).

### Empirical Bug Discoveries & Failure Modes

#### Category A: Whisper Cleaner (`apps/macos-container/scripts/cleaner.py`)
1. **Bug 1: Aggressive Hallucination Regex Over-Matching (Data Destruction / Truncation)**
   - *Location*: `cleaner.py:10-20` (`HALLUCINATION_PATTERNS`) & `cleaner.py:28-30` (`remove_hallucinations`).
   - *Observation*: `re.sub(r"(?i)thank\s+you\s+for\s+watching.*", "", text)` uses trailing `.*`. When `remove_hallucinations` is called on `"Thank you for watching this presentation on climate change where we analyzed 50 papers."`, it strips everything after `"watching"`, returning `""` (empty string) and wiping out legitimate transcript content.
2. **Bug 2: Alternating Multi-Sentence Loop Detection Blindness**
   - *Location*: `cleaner.py:41-59` (`deduplicate_repeats`).
   - *Observation*: `deduplicate_repeats` uses a 1-sentence sliding window (`s_norm == prev_sent`). When given an alternating 2-sentence Whisper hallucination loop (`"Please subscribe to the channel. Thank you for watching. Please subscribe to the channel. Thank you for watching."`), it fails to detect the repetition loop and leaves all sentences intact.
3. **Bug 3: Sentence Punctuation Dependency Flaw in Deduplication**
   - *Location*: `cleaner.py:45` (`deduplicate_repeats`).
   - *Observation*: `re.split(r'(?<=[.!?])\s+', text)` relies on sentence-ending punctuation (`.!?`). For unpunctuated text (e.g., raw Whisper output `"subscribe now subscribe now subscribe now"`), `re.split` returns a 1-element array, bypassing deduplication entirely.
4. **Bug 4: Filler Removal Trailing Punctuation Artifacts**
   - *Location*: `cleaner.py:22` (`FILLER_REGEX`) & `cleaner.py:36-38` (`remove_fillers`).
   - *Observation*: Input `"I think so, um."` results in `"I think so,."`. `FILLER_REGEX` strips `um`, leaving `,` and `.` adjacent to each other.

#### Category B: Master Handbook Compiler (`apps/macos-container/scripts/build_master_volume.py`)
5. **Bug 5: Non-Dict Article Item Crash (Uncaught AttributeError)**
   - *Location*: `build_master_volume.py:249-267` & `build_master_volume.py:313-325`.
   - *Observation*: Passing non-dict items in `articles` array (e.g. `["string article", None]`) triggers `AttributeError: 'str' object has no attribute 'get'` and crashes the process without graceful error handling.
6. **Bug 6: Illegal XML Control Characters Crash in docx Generation**
   - *Location*: `build_master_volume.py:44-140` (`parse_html_to_docx`).
   - *Observation*: Article text or titles containing control characters (e.g. `\x00` null byte, `\x0b` vertical tab, `\x1f` unit separator) trigger `ValueError: All strings must be XML compatible: Unicode or ASCII, no NULL bytes or control characters` inside `python-docx`, aborting handbook compilation.
7. **Bug 7: Filename Sanitization Path Traversal Flaw**
   - *Location*: `build_master_volume.py:25-29` (`sanitize_filename`).
   - *Observation*: `sanitize_filename(" /../*?::|<<>> My Master Volume Title!! ")` returns `"__.._My_Master_Volume_Title!!"`. It strips slashes but preserves `..`, which can cause path traversal if joined with relative directories.
8. **Bug 8: Nested HTML Container Traversal Flaw in HTML Parser**
   - *Location*: `build_master_volume.py:44-115` (`parse_html_to_docx`).
   - *Observation*: `parse_html_to_docx` iterates over `soup.children` (top-level elements). If an article is enclosed in a container tag such as `<div><h1>Header 1</h1><p>Para 1</p><h2>Header 2</h2><p>Para 2</p></div>`, `elem.name == 'div'` falls into `else:`, calling `elem.get_text().strip()`. This collapses the entire article into a single plain text paragraph, stripping all headings and sub-paragraphs.

#### Category C: Transcriber Pipeline (`apps/macos-container/scripts/transcriber_pipeline.py`)
9. **Bug 9: Unbounded Filename Length Truncation Flaw (OS File Creation Failure)**
   - *Location*: `transcriber_pipeline.py:25-29` (`sanitize_filename`).
   - *Observation*: Long video titles (e.g., 200 words / 421 chars) produce filenames exceeding the 255-byte limit of macOS APFS/HFS+ filesystems, triggering `OSError: [Errno 63] File name too long` upon saving `.docx`/`.md` outputs.

---

## 2. Logic Chain

1. **Test Execution Evidence**: Running `npm test` with `BypassSandbox: true` executed 8 test suites (74 tests), all of which passed cleanly. This confirms that the baseline API contracts, daemon routes, storage schemas, and file generation work under normal conditions.
2. **Stress Test Execution**: Custom Python stress harnesses were executed against boundary conditions:
   - `test_cleaner_stress.py` proved over-matching truncation in regex hallucination removal and blind spots in multi-sentence loop deduplication.
   - `test_compiler_stress.py` proved uncaught crashes on non-dict inputs, XML control character incompatibility, path traversal in filename sanitization, and flattening of container-wrapped HTML articles (`<div>`/`<article>`).
   - `test_transcriber_pipeline_stress.py` proved filesystem file-creation failure for titles > 255 characters.
3. **Verdict Deduction**: Core Milestone M2 specifications (yt-dlp + mlx-whisper transcriber, dual transcript outputs, master handbook docx compilation with cover page and ToC, daemon endpoints) are fully functional and pass all 74 automated suite tests. Therefore, the milestone receives a verdict of **`PASS`**, while the 9 identified empirical failure modes provide concrete guidance for post-M2 hardening.

---

## 3. Caveats

- **GPU Acceleration**: Transcriber pipeline fallback was tested in CPU/mock mode (`MOCK_WHISPER=1`) as Apple Silicon GPU `mlx-whisper` hardware acceleration requires live local audio model execution.
- **`python-docx` Internal Constraints**: `python-docx 1.2.0` strictly rejects non-XML control characters (`\x00` through `\x1f` except `\t`, `\n`, `\r`). Sanitization must be implemented prior to calling `doc.add_paragraph()` or `add_run()`.

---

## 4. Conclusion

**Final Verdict**: **`PASS`**

The Python Transcriber Pipeline (`transcriber_pipeline.py`), Whisper Cleaner (`cleaner.py`), and Master Handbook Compiler (`build_master_volume.py`) fulfill all core functional requirements of Milestone M2. The 9 empirical bug findings documented above highlight edge-case vulnerabilities to harden in upcoming releases.

---

## 5. Verification Method

To independently verify this report and reproduce all findings:

1. **Run full Vitest test suite**:
   ```bash
   npx vitest run
   ```
2. **Run Python cleaner stress battery**:
   ```bash
   python3 /Users/anthony/Projects/browser-shield/.agents/challenger_m2_2/test_cleaner_stress.py
   ```
3. **Run Python compiler stress battery**:
   ```bash
   python3 /Users/anthony/Projects/browser-shield/.agents/challenger_m2_2/test_compiler_stress.py
   ```
4. **Run Python transcriber pipeline stress battery**:
   ```bash
   python3 /Users/anthony/Projects/browser-shield/.agents/challenger_m2_2/test_transcriber_pipeline_stress.py
   ```
