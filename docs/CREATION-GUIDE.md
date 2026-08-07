# Browser Shield - Creation & Architecture Guide

This document describes the technical architecture, design patterns, and engineering decisions behind **Browser Shield**.

---

## Architecture Overview

`browser-shield` is structured as a TypeScript monorepo providing shared behavior protection modules to both Chrome (MV3) and Safari Web Extensions.

```text
browser-shield/
├── apps/
│   └── macos-container/       # SwiftUI host application
├── packages/
│   ├── core/                  # Behavior protection engine modules
│   │   ├── selection.ts
│   │   ├── contextmenu.ts
│   │   ├── autoplay.ts
│   │   ├── tracking.ts
│   │   ├── modifier-links.ts
│   │   └── engine.ts
│   ├── settings/              # Inheritance math & storage adapter
│   └── ui/                    # Extension Popup & Options page HTML/CSS/TS
├── extensions/
│   ├── chrome/                # Chrome MV3 manifest & background worker
│   └── safari/                # Safari Web Extension manifest
└── dist/
    ├── chrome/                # Compiled output for Chrome
    └── safari/                # Compiled output for Safari
```

---

## 3-Tier Precedence Engine

Settings evaluation follows a deterministic hierarchy:

```text
Global Defaults
      ↓
Editable Presets
      ↓
Domain Rules & Overrides
```

If a domain has `enabled: false`, `engine.ts` halts early before registering DOM interceptors, ensuring complete compatibility on complex web applications like Google Docs.

---

## Build System & Test Fixtures

- **Build Script:** `node build.js` uses Vite to bundle TypeScript modules into standalone IIFE content scripts and browser extension popups in `dist/chrome` and `dist/safari`.
- **Test Suite:** `npm test` runs Vitest against matcher algorithms and URL tracking query parameter cleaning logic.
- **Fixture:** `tests/fixtures/test-hostile.html` provides interactive verification for selection, right-click, video autoplay, tracking parameters, and SPA link overrides.
