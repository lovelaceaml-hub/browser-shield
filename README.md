# browser-shield

Personal, privacy-first web-behavior correction extension and Mac app for Safari and Chrome. Restores browser sovereignty by neutralizing hostile website scripts (selection blocking, context menu hijacking, video autoplay, tracked URLs, link click overrides).

## Quick links

- **Rebuild Plan (canonical):** [docs/PLAN-1-browser-shield-rebuild.md](file:///Users/anthony/Projects/browser-shield/docs/PLAN-1-browser-shield-rebuild.md)
- **Handoff:** [docs/HANDOFF.md](file:///Users/anthony/Projects/browser-shield/docs/HANDOFF.md)
- **Spec Document (stale, pre-rebuild):** [docs/SPEC-BROWSER-SHIELD.md](file:///Users/anthony/Projects/browser-shield/docs/SPEC-BROWSER-SHIELD.md)
- **Storage (Google Drive):** [Browser Shield Storage](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield) — emergency archive output and WATV Media sermon transcripts are here; the planned legacy migration remains pending.
- **First WATV transcript:** [Faith and God’s Will — clean reading Word](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Browser%20Shield/watvmedia.org/Faith_and_God%E2%80%99s_Will_-_YouTube_Captions_-_Clean_Reading.docx)
- **Status:** Rebuild in progress. Emergency archives are complete for Ahnsahnghong, Jerusalem Mother, Church of God Wiki, and static watvmedia material; 31 WATV Media Sermon YouTube caption transcript sets are saved, and 17 listed sermons need a later fallback because no public English/Korean caption track was available. Corrected watv.org section archives are in progress. Section 2 remains gated by the Section 1 reboot/review status.

## Architecture Overview

- **Core Engine:** TypeScript monorepo (`packages/core`)
- **Target Extensions:** macOS Safari Web Extension + Chrome MV3 Extension
- **Container App:** SwiftUI macOS app (`apps/macos-container`)
