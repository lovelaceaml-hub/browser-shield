# SPEC-BROWSER-SHIELD: Master Specification (V1 through Ultimate Extension Suite)

> **Stale, pre-rebuild. Do not work from this file.** The current plan is [PLAN-1-browser-shield-rebuild.md](PLAN-1-browser-shield-rebuild.md); current status is in [HANDOFF.md](HANDOFF.md).

**Project Name:** `browser-shield`  
**Repository:** https://github.com/lovelaceaml-hub/browser-shield  
**Target Platforms:** macOS Safari & macOS Chrome (Shared TypeScript core engine + SwiftUI Mac Host)  
**Status:** Master Specification Locked  

---

## 1. Executive Summary

`browser-shield` is a unified, privacy-first web sovereignty toolkit and extension suite for macOS Safari and Chrome. It combines behavior correction (selection, context menu, autoplay, tracking cleanup), site-specific adapters (YouTube, Instagram, Reddit), privacy & anti-fingerprinting defenses, element hiding, custom CSS/JS snippets, pattern redirect routing, and the unified capabilities of **Website to Word** (article capture to `.docx`) and **Video Transcriber** (yt-dlp + mlx-whisper video transcripts).

---

## 2. Platform Architecture & Monorepo Layout

```text
browser-shield/
├── apps/
│   └── macos-container/       # SwiftUI host app & macOS Menu Bar status item
├── packages/
│   ├── core/                  # Behavior protection engine modules
│   │   ├── selection.ts
│   │   ├── contextmenu.ts
│   │   ├── autoplay.ts
│   │   ├── tracking.ts
│   │   ├── modifier-links.ts
│   │   ├── media.ts           # Media suite & hotkeys
│   │   ├── inspector.ts       # Visual element picker
│   │   ├── snippets.ts        # Custom CSS/JS injector
│   │   ├── redirect.ts        # Pattern redirect & unwrapper
│   │   ├── privacy.ts         # Phase 3: sendBeacon, visibilitychange, canvas defenses
│   │   ├── site-adapters/     # Phase 3: YouTube, Instagram, Reddit, Cloudflare adapters
│   │   └── tools/             # Phase 3: Article capture & video transcription bridge
│   ├── settings/              # 3-tier precedence & CloudKit sync store
│   └── ui/                    # Shared popup & options dashboard
├── extensions/
│   ├── chrome/                # Chrome MV3 extension bundle
│   └── safari/                # Safari Web Extension bundle
├── tests/
│   └── fixtures/              # Hostile test pages & verification scripts
├── docs/
│   └── SPEC-BROWSER-SHIELD.md
├── package.json
└── README.md
```

---

## 3. Master Feature Matrix

### Tier 1: Core Behavior Shields (V1 - Built)
1. **Restore Selection & Copy:** CSS `user-select` override + event handler protection.
2. **Protect Context Menus:** Suppress hostile right-click cancellation.
3. **Stop Video Autoplay:** Intercept `play()` prior to user interaction.
4. **Clean Link Tracking:** Strip `utm_*`, `fbclid`, `gclid`, `mc_eid`, etc.; remove `ping`.
5. **Protect Cmd-Click Links:** Prevent SPA router hijacking on Cmd/Middle-click.

### Tier 2: Behavior & Code Customization (Phase 2 - Built)
6. **Media Suite:** Hover native controls button + `[`/`]` playback speed hotkeys + volume memory.
7. **Visual Element Hiding:** Inspector element picker + saved CSS selector rules.
8. **Custom CSS & JS Snippets:** Early `<head>` CSS injection + domain JS runner + snippet library.
9. **Pattern Redirects & Link Unwrapper:** Regex domain redirects (`reddit.com` -> `old.reddit.com`) + exit link unwrappers.

### Tier 3: Universal Extension Tools & Site Adapters (Phase 3)
10. **Website-to-Word Integration:** Single-click "Capture Article to Word" directly from toolbar popup & context menu.
11. **Video Transcriber Integration:** Single-click "Transcribe Video to Word" linking into local helper server (`127.0.0.1:8765`).
12. **Isolated Site Adapters Engine:**
    - **YouTube:** Hide Shorts & Playables, fast-forward ad overlays, caption persistence.
    - **Instagram:** Suppress forced login prompts and modal popups.
    - **Reddit:** Bypass popups and force unblocked layouts.
    - **Cloudflare / Captcha:** Pass-through compatibility optimization.
13. **User-Editable Site Adapter Database & Rule Sync:** Edit site adapter rules in Options page with versioned rule feed updates.

### Tier 4: Privacy Defenses & Native Mac Integration (Phase 4)
14. **Full Anti-Fingerprinting Suite:**
    - Block `navigator.sendBeacon` telemetry & hyperlink auditing.
    - Suppress `visibilitychange` (stop websites from observing tab switching).
    - Block unauthorized clipboard overwrites.
    - Anti-canvas fingerprinting protection with per-site kill switches.
15. **macOS Menu Bar Status Item:** Quick menu bar item for 1-click pause/resume and quick site status.
16. **Private Apple CloudKit Sync:** Automatic CloudKit settings synchronization across Mac and Apple devices.

---

## 4. Multi-Step Execution Roadmap

| Phase | Description | Status |
|---|---|---|
| **Phase 1** | Core 5 Shields, Settings Matcher, Chrome & Safari Manifests | ✅ Completed |
| **Phase 2** | Media Suite, Visual Inspector, Custom CSS/JS, Pattern Redirects | ✅ Completed |
| **Phase 3** | Website-to-Word & Video Transcriber Unified Tool Suite + Site Adapters | 🚀 Next |
| **Phase 4** | Anti-Fingerprinting Defenses + macOS Menu Bar Status Item + CloudKit Sync | 📋 Scheduled |

---

## 5. Verification Plan

1. **Unit Test Suite:** Test site adapters, article capture parsers, sendBeacon interceptor, and CloudKit schema serializers.
2. **Browser Verification:** Verify unified popup containing capture, transcription, and shield controls in Chrome and Safari.
