# browser-shield

Personal, privacy-first web-behavior correction extension and Mac app for Safari and Chrome. Restores browser sovereignty by neutralizing hostile website scripts (selection blocking, context menu hijacking, video autoplay, tracked URLs, link click overrides).

## Quick links

- **Spec Document:** [docs/SPEC-BROWSER-SHIELD.md](file:///Users/anthony/Projects/browser-shield/docs/SPEC-BROWSER-SHIELD.md)
- **Storage (Google Drive):** [Browser Shield Storage](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Anthony%20Mac%20Storage/Browser%20Shield)
- **Status:** Ultimate Suite fully built, tested, and active.

## Architecture Overview

- **Core Engine:** TypeScript monorepo (`packages/core`)
- **Target Extensions:** macOS Safari Web Extension + Chrome MV3 Extension
- **Container App:** SwiftUI macOS app (`apps/macos-container`)
