# SPEC-BROWSER-SHIELD: Browser Shield V1 & Phase 2 Expansion

**Project Name:** `browser-shield`  
**Repository Path:** `/Users/anthony/Projects/browser-shield`  
**Target Platforms:** macOS Safari & macOS Chrome (Shared TypeScript core engine)  
**Status:** Phase 2 Expansion Spec Locked  

---

## 1. Executive Summary

`browser-shield` is a personal, privacy-first web-behavior correction extension and Mac companion app. It prevents websites from overriding browser-native behavior—stopping site scripts that disable text selection, block right-click context menus, force video autoplay, track clicks via query parameters, or hijack modifier link opening.

Phase 2 expands `browser-shield` into a comprehensive web control suite with Media Tools, Visual Element Hiding, Custom CSS/JS Snippets, and Pattern Redirect Routing.

---

## 2. Platform & Target Scope

- **Primary Browsers:** macOS Safari (via Safari Web Extension) & macOS Chrome (Manifest V3 extension).
- **Core Engine:** Single shared TypeScript core (`packages/core`) compiled to standalone extension bundles.
- **Mac Container App:** Lightweight SwiftUI macOS application to package the Safari Web Extension (`.appex`), show extension setup status, and handle settings export/import.

---

## 3. Core Protections (V1 + Phase 2 Expansion)

### V1 Core Engine
1. **Restore Selection & Copy/Cut/Paste:** Override CSS `user-select: none` and neutralize event cancellation.
2. **Protect Context Menus:** Suppress hostile `contextmenu` cancellation to restore right-click menus.
3. **Stop Unwanted Autoplay:** Intercept `HTMLMediaElement.prototype.play()` prior to user interaction.
4. **Strip Tracked Links & Query Parameters:** Clean tracking parameters (`utm_*`, `fbclid`, `gclid`, etc.) and `ping` attributes.
5. **Protect Modifier Links (Cmd-Click / Middle-Click):** Prevent single-page apps from overriding background tab link opening.

### Phase 2 Expansion Suite
6. **Media Suite:**
   - Non-destructive hover toggle button to bring up native HTML5 video controls on custom players.
   - Global playback speed hotkeys (`[` to slow down, `]` to speed up, `\` to reset to 1.0x).
   - Domain-level volume memory and auto-muted start option.

7. **Visual Click-to-Hide Inspector & Element Blocker:**
   - "Hide Element" mode in extension popup: highlights elements under cursor with a target overlay.
   - Click to hide target element instantly and auto-generate stable CSS selectors.
   - Saved hidden element rules viewable and undoable in Options page.

8. **Custom CSS & JavaScript Snippet Engine:**
   - Early `<head>` injection for per-domain custom CSS (`document_start`) to prevent unstyled flash.
   - Domain-scoped JavaScript snippet execution.
   - Reusable snippet library for common tweaks (Dark Mode overrides, Font scaling).

9. **Pattern Redirects & Outbound Link Unwrapper:**
   - Regex/pattern-based URL redirection rules (e.g. `reddit.com` -> `old.reddit.com`).
   - Outbound exit link unwrapping (extract real destination URL from `out.site.com?url=...`).

---

## 4. Architecture & Monorepo Layout

```text
browser-shield/
├── apps/
│   └── macos-container/       # SwiftUI host app for Safari extension & setup
├── packages/
│   ├── core/                  # TypeScript protection engine & DOM interceptors
│   │   ├── selection.ts
│   │   ├── contextmenu.ts
│   │   ├── autoplay.ts
│   │   ├── tracking.ts
│   │   ├── modifier-links.ts
│   │   ├── media.ts           # Phase 2: Media suite & hotkeys
│   │   ├── inspector.ts       # Phase 2: Click-to-hide element inspector
│   │   ├── snippets.ts        # Phase 2: Custom CSS/JS injector
│   │   ├── redirect.ts        # Phase 2: Pattern redirect & unwrapper
│   │   └── engine.ts
│   ├── settings/              # Settings schema & 3-tier matcher
│   ├── site-rules/            # Site matcher & rule registry
│   └── ui/                    # Shared popup & options page components
├── extensions/
│   ├── chrome/                # Chrome MV3 extension bundle
│   └── safari/                # Safari Web Extension bundle
├── tests/
│   └── fixtures/              # Test HTML pages for hostile behavior verification
├── docs/
│   └── SPEC-BROWSER-SHIELD.md
├── package.json
└── README.md
```

---

## 5. Settings Hierarchy & Storage Model

```text
Built-in Safe Defaults
        ↓
Personal Editable Presets (e.g., Default, Strict, Media-Friendly)
        ↓
Domain / URL Overrides (Rules, Hidden Elements, Custom CSS/JS, Redirects)
```

---

## 6. Verification Plan

1. **Unit Test Suite:**
   - Verify pattern redirect matcher and exit link unwrappers.
   - Test playback speed calculation and selector generator.
2. **Interactive Fixture Verification:**
   - Test visual element inspector against banner overlays.
   - Test media speed hotkeys (`[`, `]`, `\`).
   - Verify custom CSS injection at `document_start`.
