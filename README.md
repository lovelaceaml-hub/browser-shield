# browser-shield

Personal, privacy-first web-behavior correction extension and Mac app for Safari and Chrome. Restores browser sovereignty by neutralizing hostile website scripts (selection blocking, context menu hijacking, video autoplay, tracked URLs, link click overrides).

## Quick links

- **Rebuild Plan (canonical):** [docs/PLAN-1-browser-shield-rebuild.md](file:///Users/anthony/Projects/browser-shield/docs/PLAN-1-browser-shield-rebuild.md)
- **Spec Document (stale, pre-rebuild):** [docs/SPEC-BROWSER-SHIELD.md](file:///Users/anthony/Projects/browser-shield/docs/SPEC-BROWSER-SHIELD.md)
- **Storage (Google Drive):** [Browser Shield Storage](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Anthony%20Mac%20Storage/Browser%20Shield) — moving to `My Drive/Browser Shield/` during the rebuild
- **Status:** Rebuild in progress (Steps plan, Section 1 next). Audits on 2026-08-10 found the previous "fully built" claim false — see the plan's audit summary. The video transcriber pipeline works; crawler/capture/CLI/dashboard are being rebuilt.

## Architecture Overview

- **Core Engine:** TypeScript monorepo (`packages/core`)
- **Target Extensions:** macOS Safari Web Extension + Chrome MV3 Extension
- **Container App:** SwiftUI macOS app (`apps/macos-container`)
