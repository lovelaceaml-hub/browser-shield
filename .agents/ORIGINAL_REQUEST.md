# Original User Request

## 2026-08-07T23:06:51Z

Expand `browser-shield` (`/Users/anthony/Projects/browser-shield`) into the Browser Shield Ultimate Suite: a unified web sovereignty, crawler, document compiler, video transcriber, and privacy protection platform for macOS Safari and Chrome.

Working directory: `/Users/anthony/Projects/browser-shield`
Integrity mode: `development`

## Requirements

### R1. Web Crawler & Batch Capture Engine
- Implement 3 crawling modes:
  1. Category & Site Crawler: Recursively scan category index pages, discover article/video links, build an editable queue, and process in batches.
  2. Multi-Tab / Link Scanner: Scan open browser tabs or selected links into a 1-click batch download queue.
  3. Background Domain Archiver: Mirror specified domain sections into structured offline document folders.

### R2. Document Compiler & Output Formatter (Website-to-Word Engine)
- Extract clean article content (title, domain, timestamp, main text, headings, images).
- Provide Dual Output:
  - Individual .docx / Markdown files per page saved to ~/Downloads/Website Captures/.
  - Single Compiled Master Volume / Handbook .docx with title page, auto-generated Table of Contents, and structured chapters.

### R3. Complete Video Transcriber Suite
- Auto-detect video embeds (YouTube, Vimeo, LMS sites).
- Multi-video batch queue processing.
- Connect to local Mac helper for yt-dlp download and mlx-whisper transcription.
- Dual Transcript Output: Timestamped Word document + Clean Reading transcript (removing hallucination loops and filler).

### R4. Mac Helper Daemon, Terminal CLI, & Local Web App
- Implement Mac helper daemon running on http://127.0.0.1:8765 with launchd plist setup.
- Build browser-shield Terminal CLI supporting browser-shield crawl <url>, browser-shield transcribe <url>, and browser-shield capture <url>.
- Serve local web dashboard at http://127.0.0.1:8765 displaying active crawl queues, transcription status, and document library.

### R5. Extension UI Unification (Chrome & Safari)
- Update Extension Popup with 1-click actions: "Crawl Site", "Capture Article to Word", "Transcribe Video", "Hide Element".
- Update Options Page with interactive Crawler Queue Manager, Transcriber Queue Manager, Site Adapters Editor, Custom CSS/JS Editor, and Pattern Redirects Manager.

## Acceptance Criteria

### Web Crawler & Document Generation
- [ ] Crawling a category page extracts article links and builds an editable queue.
- [ ] Captured articles produce both individual .docx files and a compiled master handbook with a Table of Contents.

### Video Transcriber & Helper API
- [ ] Local helper daemon responds to POST http://127.0.0.1:8765/transcribe and triggers yt-dlp + mlx-whisper.
- [ ] Dual transcript files (timestamped + clean reading) are saved to ~/Documents/Video Transcripts/.

### Terminal CLI & Extension UI
- [ ] Running browser-shield --help in terminal displays crawl, transcribe, and capture commands.
- [ ] Chrome MV3 and Safari Web Extension bundles build cleanly (npm run build) and pass unit tests (npm test).
- [ ] Private GitHub backup is pushed to lovelaceaml-hub/browser-shield.
