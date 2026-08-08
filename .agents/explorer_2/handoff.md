# Handoff Report — Explorer 2: Mac Helper Daemon, Terminal CLI, Video Transcriber Suite & Local Web App

**Author:** Explorer 2 (Helper Daemon, CLI & Video Transcriber Explorer)  
**Target Project:** `browser-shield` (`/Users/anthony/Projects/browser-shield`)  
**Working Directory:** `/Users/anthony/Projects/browser-shield/.agents/explorer_2/`  
**Date:** 2026-08-07  

---

## 1. Observation

Direct observations from codebase investigation, existing launchd infrastructure, local Python environments, and standing environment skills:

### 1.1 Existing Daemon & LaunchAgent Infrastructure
- **Existing Video Transcriber Service**: A standing launchd daemon is installed on this Mac at `/Users/anthony/Library/LaunchAgents/com.anthony.video-transcriber.plist`.
  - **Executable Path**: `/Users/anthony/Projects/video-transcriber/.venv/bin/python3`
  - **Script Path**: `/Users/anthony/Projects/video-transcriber/companion/server.py`
  - **Log Files**: `/Users/anthony/Library/Application Support/VideoTranscriber/logs/server.log`
- **Server Mechanics (`companion/server.py:89-304`)**:
  - Listens on `http://127.0.0.1:8765` (port candidates: `8765`, `8766`, `8767`, `18765`).
  - Implements DNS-rebinding security via `Host` header verification (`127.0.0.1`, `localhost`).
  - Auth token validation via `X-VT-Token` header read from `~/Library/Application Support/VideoTranscriber/token`.
  - Existing HTTP routes: `GET /status`, `GET /folder`, `GET /jobs/:id`, `GET /open`, `GET /`, `POST /jobs`, `POST /folder`, `POST /probe`.

### 1.2 Video Transcriber Suite & Python Environment
- **Python Environment**: Dedicated virtualenv at `/Users/anthony/Projects/video-transcriber/.venv`.
- **Installed Packages & Dependencies**:
  - `mlx-whisper`: Apple Silicon Metal GPU accelerated Whisper transcription (`whisper-small-mlx`, `whisper-medium-mlx` for Korean).
  - `yt-dlp`: Video and audio extraction engine.
  - `imageio-ffmpeg`: Symlinked automatically into PATH (`~/Library/Application Support/VideoTranscriber/bin/ffmpeg`) as required by Whisper.
  - `python-docx`: Version `1.2.0` verified present on the Mac environment.
- **Current Output Deficit vs R3 Requirement**:
  - `video-transcriber/companion/docgen.py:1-78` currently only outputs a single Markdown file (`.md`) with raw timestamps.
  - **Requirement R3 explicitly requires Dual Transcript Output**:
    1. **Timestamped Word Document (`.docx`)**: Timestamped paragraph blocks (`[HH:MM:SS]`) with video metadata header saved to `~/Documents/Video Transcripts/`.
    2. **Clean Reading Transcript Document (`.docx` & `.md`)**: Filler words stripped ("um", "uh", "you know"), Whisper hallucination loops removed (repeated phrases, "Thank you for watching", "Subtitles by..."), merged into flowing, clean reading paragraphs.

### 1.3 Terminal CLI & Local Web Dashboard State
- **Terminal CLI State**:
  - `browser-shield` root currently lacks a CLI script entrypoint in `package.json` / `bin/`.
  - Requirement R4 specifies `browser-shield` CLI with subcommands: `crawl`, `transcribe`, `capture`, `daemon`, `dashboard`.
- **Web Dashboard State**:
  - `server.py:263-283` serves a simple HTML status table displaying recent jobs.
  - Requirement R4 requires an interactive Web Dashboard at `http://127.0.0.1:8765` featuring active crawl queues, transcription status, and document library.

---

## 2. Logic Chain

From the observed system state and project requirements R3 & R4, we derive the technical architecture and specifications:

```
[Browser Extension / Popup / Options]  <--->  [Browser Shield CLI (`browser-shield`)]
                                   │           │
                                   ▼           ▼
                      [Mac Helper Daemon (`127.0.0.1:8765`)]
                                   │
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
 [Video Transcriber]       [Crawl & Capture Engine]   [Local Web Dashboard]
 (yt-dlp + mlx-whisper)   (Site crawl & handbook)     (Queue, Status, Docs)
         │                         │                         │
         ▼                         ▼                         ▼
 Dual Transcripts (.docx)  Handbook Docx (.docx)      Interactive Web App
 ~/Documents/Video Transcripts/  ~/Downloads/Website Captures/  http://127.0.0.1:8765
```

### 2.1 Mac Helper Daemon Architecture & API Contracts
The daemon process (`helper/server.py`) will run via `launchd` plist `com.anthony.browser-shield.helper.plist` on `http://127.0.0.1:8765`.

#### Unified API Endpoints Contract:
| Method | Route | Description | Request Payload / Query | Response Payload |
|---|---|---|---|---|
| `GET` | `/status` | Daemon health & version check | None | `{ ok: true, version: "2.0.0", daemon: "BrowserShieldHelper", activeJobs: 0 }` |
| `POST` | `/transcribe` | Submit video for transcription | `{ url, page_url?, audio_only?, language?, send_to_plaud?, output_folder? }` | `{ id: "job_123", state: "queued", title: "...", site: "YouTube" }` |
| `POST` | `/crawl` | Submit URL for category/site crawl | `{ url, mode: "category"|"links"|"domain", max_depth?, compile_master_volume? }` | `{ id: "crawl_456", state: "queued", discovered_links: 12 }` |
| `POST` | `/capture` | Submit article content for docx export | `{ title, url, domain, capturedAt, content_html, compile? }` | `{ ok: true, docx_path: "...", md_path: "..." }` |
| `POST` | `/compile` | Compile queued articles into Master Volume handbook | `{ title, subtitle, articles: [...] }` | `{ ok: true, handbook_path: "..." }` |
| `GET` | `/jobs` | Retrieve all active and recent jobs | `?type=all|transcribe|crawl` | `{ jobs: [{ id, state, progress, detail, title, main_file, created }] }` |
| `GET` | `/jobs/:id` | Status of single job | Path param `:id` | `{ id, state, progress, detail, error, output_dir, main_file }` |
| `GET` | `/documents` | List compiled docs & transcripts | `?category=captures|transcripts` | `{ documents: [{ title, path, size, modifiedAt, category }] }` |
| `GET` | `/open` | Reveal file/folder in Finder | `?file=<path>` or `?job=<id>` | `{ ok: true }` |
| `GET` | `/` | Serve interactive Local Web Dashboard | None | `HTML Document` (Dashboard Single-Page App) |

### 2.2 Dual Transcript Video Transcriber Pipeline (R3)
The transcription pipeline processes video inputs into two distinct Word documents using `python-docx` 1.2.0:

```
[Video URL] ──> [yt-dlp Download] ──> [Audio Extraction (ffmpeg)]
                                            │
                                            ▼
                              [mlx-whisper GPU Engine]
                              (small/medium-mlx model)
                                            │
                                            ▼
                               [Raw Timestamped Segments]
                                            │
                 ┌──────────────────────────┴──────────────────────────┐
                 ▼                                                     ▼
   [Timestamped Docx Generator]                           [Clean Reading Post-Processor]
   - Styled metadata header                               - Filter Whisper hallucination loops
   - [HH:MM:SS] bold Navy timestamps                      - Strip filler words (um, uh, you know)
   - 30-45s paragraph blocks                              - Merge lines into thematic paragraphs
                 │                                                     │
                 ▼                                                     ▼
 `<title>_timestamped.docx`                                `<title>_clean.docx` & `.md`
```

1. **Hallucination & Artifact Filtering Algorithm (`cleaner.py`)**:
   - Detect and remove duplicate sentence loops caused by Whisper stalls during silence.
   - Strip default subtitle endings (e.g., `"Thank you for watching!"`, `"Subtitles by..."`, `"Amara.org"`).
   - Filter verbal disfluencies (`"um"`, `"uh"`, `"you know"`, `"like"`) while preserving narrative cohesion.
2. **Dual File Output Paths**:
   - `~/Documents/Video Transcripts/{Site_Name}/{Sanitized_Title}_timestamped.docx`
   - `~/Documents/Video Transcripts/{Site_Name}/{Sanitized_Title}_clean.docx`
   - `~/Documents/Video Transcripts/{Site_Name}/{Sanitized_Title}_clean.md`

### 2.3 Terminal CLI Architecture (`browser-shield` executable)
The CLI will be defined in `package.json` under `"bin": { "browser-shield": "./bin/cli.js" }` and executable in shell.

#### Command Syntax & Option Matrix:
```bash
# 1. Web Crawler Command
browser-shield crawl <url> [options]
  --mode <category|links|domain>  # Crawling mode (default: category)
  --depth <number>                # Recursive depth limit (default: 2)
  --out <directory>               # Target export dir (default: ~/Downloads/Website Captures/)
  --compile                       # Auto-compile into Master Handbook .docx

# 2. Video Transcriber Command
browser-shield transcribe <url> [options]
  --audio-only                    # Download audio stream only
  --language <en|ko|auto>         # Language model override
  --plaud                         # Sync copy to Personal Plaud app
  --out <directory>               # Target export dir (default: ~/Documents/Video Transcripts/)
  --format <dual|docx|md>         # Output format selection (default: dual)

# 3. Article Capture Command
browser-shield capture <url> [options]
  --out <directory>               # Target export dir (default: ~/Downloads/Website Captures/)
  --docx                          # Export as formatted .docx
  --md                            # Export as Markdown file

# 4. Helper Daemon Management Command
browser-shield daemon <start|stop|status|restart>
  start                           # launchctl load ~/Library/LaunchAgents/com.anthony.browser-shield.helper.plist
  stop                            # launchctl unload plist
  status                          # Check status endpoint at http://127.0.0.1:8765/status
  restart                         # Unload and reload daemon plist

# 5. Local Dashboard Launcher
browser-shield dashboard          # Open http://127.0.0.1:8765 in default browser
```

### 2.4 Local Web Dashboard Architecture (`http://127.0.0.1:8765`)
The daemon will serve a responsive single-page Web App at `http://127.0.0.1:8765/`:
- **Header**: Live daemon health indicator, active worker task counter, quick system stats.
- **Section 1: Active Crawl Queues**: Displays batch crawl jobs, discovered link hierarchy, item progress bars, pause/resume/cancel controls.
- **Section 2: Transcription Status**: Displays active yt-dlp download progress %, mlx-whisper processing stage, language model used, Plaud sync status, and dual file links.
- **Section 3: Document Library**: Interactive browser for `~/Downloads/Website Captures/` and `~/Documents/Video Transcripts/`. Includes 1-click "Reveal in Finder" (`GET /open?file=...`) and file preview triggers.

---

## 3. Caveats

1. **Mac TCC Permissions for LaunchAgents**:
   - `launchd` background daemons cannot access protected user folders (`~/Documents`, `~/Downloads`) if run under system launchd context without user GUI session token.
   - **Mitigation**: LaunchAgent plist MUST be located in `~/Library/LaunchAgents/com.anthony.browser-shield.helper.plist` (User Agent domain), running with user privileges.
2. **Node Path & npx Cache Prefix**:
   - `launchd` environment PATH does NOT include NVM Node paths (`~/.nvm/versions/node/...`). Plist must use explicit binary paths or configure `PATH` environment variable.
   - Any `npm`/`npx` call on Anthony's Mac MUST be prefixed with `npm_config_cache=/tmp/npm-cache`.
3. **No Pandoc / No LibreOffice**:
   - The Mac environment lacks `pandoc` and `LibreOffice`. All `.docx` generation MUST use `python-docx` 1.2.0.
4. **Apple Silicon Metal GPU Acceleration**:
   - `mlx-whisper` requires Apple Silicon GPU support. `transcriber.py` includes automatic fallback to `openai-whisper` CPU mode if `mlx` import fails.

---

## 4. Conclusion

The backend architecture for `browser-shield` integrates the Mac helper daemon (`http://127.0.0.1:8765`), Terminal CLI (`browser-shield`), Video Transcriber suite (`yt-dlp` + `mlx-whisper` + `python-docx`), and Local Web Dashboard:
- Daemon implementation in `helper/server.py` extends `video-transcriber`'s core into a unified HTTP server.
- Dual transcript generation (`cleaner.py` + `docgen.py`) fulfills R3 by outputting both timestamped `.docx` and cleaned reading `.docx` / `.md`.
- Terminal CLI (`bin/cli.js`) fulfills R4 by providing scriptable commands (`crawl`, `transcribe`, `capture`, `daemon`, `dashboard`).
- Local Web Dashboard served at `http://127.0.0.1:8765/` satisfies R4 acceptance criteria.

---

## 5. Verification Method

To independently verify the backend components once implemented:

1. **Helper Daemon Verification**:
   - Test health check endpoint:
     ```bash
     curl -s http://127.0.0.1:8765/status | grep '"ok":true'
     ```
   - Test transcription endpoint payload:
     ```bash
     curl -X POST http://127.0.0.1:8765/transcribe -H "Content-Type: application/json" -d '{"url":"https://www.youtube.com/watch?v=dQw4w9WgXcQ"}'
     ```
2. **CLI Command Verification**:
   - Verify `--help` output:
     ```bash
     browser-shield --help
     ```
   - Test transcribe command execution:
     ```bash
     browser-shield transcribe "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --format dual
     ```
3. **Dual Transcript Output Verification**:
   - Confirm both files generated in `~/Documents/Video Transcripts/`:
     ```bash
     ls -la "$HOME/Documents/Video Transcripts/"*"_timestamped.docx"
     ls -la "$HOME/Documents/Video Transcripts/"*"_clean.docx"
     ```
   - Convert `.docx` to HTML for visual inspection:
     ```bash
     textutil -convert html "$HOME/Documents/Video Transcripts/sample_clean.docx" -output /tmp/sample_clean.html
     ```
4. **LaunchAgent Verification**:
   - Confirm launchd job status:
     ```bash
     launchctl list | grep com.anthony.browser-shield.helper
     ```
