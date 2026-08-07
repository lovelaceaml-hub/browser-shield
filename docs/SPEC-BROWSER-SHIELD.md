# SPEC-BROWSER-SHIELD: Browser Shield V1

**Project Name:** `browser-shield`  
**Repository Path:** `/Users/anthony/Projects/browser-shield`  
**Target Platforms:** macOS Safari & macOS Chrome (Shared TypeScript core engine)  
**Status:** Locked Spec (Interview Complete)  

---

## 1. Executive Summary

`browser-shield` is a personal, privacy-first web-behavior correction extension and Mac companion app. It prevents websites from overriding browser-native behavior—stopping site scripts that disable text selection, block right-click context menus, force video autoplay, track clicks via query parameters, or hijack modifier link opening.

---

## 2. Platform & Target Scope (V1)

- **Primary Browsers:** macOS Safari (via Safari Web Extension) & macOS Chrome (Manifest V3 extension).
- **Core Engine:** Single shared TypeScript core (`packages/core`) compiled to standalone extension bundles.
- **Mac Container App:** Lightweight SwiftUI macOS application to package the Safari Web Extension (`.appex`), show extension setup status, and handle settings export/import.

---

## 3. Core 5 Protection Engine

V1 focuses on five high-value, high-reliability behavior protections:

1. **Restore Selection & Copy/Cut/Paste:**
   - Override CSS `user-select: none`.
   - Neutralize page-level `selectstart`, `copy`, `cut`, and `paste` cancellation event handlers.
   - Preserve native cursor and selection highlighting.

2. **Protect Context Menus:**
   - Intercept and suppress hostile `contextmenu` cancellation on images, text, and media elements.
   - Ensure right-click natively opens browser context menus.

3. **Stop Unwanted Autoplay:**
   - Intercept media element `play()` calls prior to user interaction.
   - Maintain element-level state machine to prevent infinite play/pause loops.

4. **Strip Tracked Links & Query Parameters:**
   - Clean known tracking parameters (`utm_*`, `fbclid`, `gclid`, `mc_eid`, etc.) on navigation and click.
   - Suppress `ping` attributes and hyperlink auditing.

5. **Protect Modifier Links (Cmd-Click / Middle-Click):**
   - Intercept link click events with `metaKey` or `button === 1`.
   - Prevent single-page apps from overriding command-click background tab behavior.

---

## 4. Architecture & Monorepo Layout

```text
browser-shield/
├── apps/
│   └── macos-container/       # SwiftUI host app for Safari extension & setup
├── packages/
│   ├── core/                  # TypeScript protection engine & DOM interceptors
│   ├── settings/              # Preset & domain inheritance store
│   ├── site-rules/            # Site matcher & rule registry
│   └── ui/                    # Shared popup & options page components
├── extensions/
│   ├── safari/                # Safari Web Extension bundle
│   └── chrome/                # Chrome Manifest V3 extension bundle
├── tests/
│   └── fixtures/              # Test HTML pages for hostile behavior verification
├── docs/
│   └── SPEC-BROWSER-SHIELD.md
├── package.json
└── README.md
```

---

## 5. Settings Hierarchy & Storage Model

Settings use a 3-tier precedence hierarchy:

```text
Built-in Safe Defaults
        ↓
Personal Editable Presets (e.g., Default, Strict, Media-Friendly)
        ↓
Domain / URL Overrides (e.g., github.com, docs.google.com)
```

- **Storage:** Standard browser local extension storage (`chrome.storage.local` / `browser.storage.local`).
- **Portability:** Built-in JSON file export & import mechanism in the Options page and Mac container app.

---

## 6. UX & Extension Popup

- **Compact Toolbar Popup:**
  - Master domain toggle: `Extension Enabled on [domain]`
  - Status indicator (Active / Paused)
  - Quick toggles for Core 5 protections:
    - [x] Text Selection & Copy
    - [x] Context Menus
    - [x] Autoplay Blocking
    - [x] Clean Link Tracking
    - [x] Cmd-Click Protection
  - Quick link to open full Options Page.

- **Options Page:**
  - Presets manager & custom rules editor.
  - Domain exception list with 1-click add/remove.
  - Import / Export settings JSON.

---

## 7. Verification Plan

1. **Local Test Fixture Suite:**
   - HTML test pages simulating hostile scripts (blocked selection, context menu override, video autoplay, tracked URLs).
2. **Browser Verification:**
   - Load unpacked extension into Chrome.
   - Run Safari extension via Xcode container app.
   - Verify zero regression on Google Docs, GitHub, and YouTube.
