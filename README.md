# browser-shield

Personal, privacy-first web-behavior correction extension and Mac app for Safari and Chrome. Restores browser sovereignty by neutralizing hostile website scripts (selection blocking, context menu hijacking, video autoplay, tracked URLs, link click overrides).

## Quick links

- [AGENTS.md](AGENTS.md): the runtime-neutral project contract every writer reads first
- **Rebuild Plan (canonical):** [docs/PLAN-1-browser-shield-rebuild.md](docs/PLAN-1-browser-shield-rebuild.md)
- **Handoff:** [docs/HANDOFF.md](docs/HANDOFF.md)
- **Spec Document (stale, pre-rebuild):** [docs/SPEC-BROWSER-SHIELD.md](docs/SPEC-BROWSER-SHIELD.md)
- **Cloud archive (GitHub Actions, not live yet):** [docs/CLOUD-ARCHIVE.md](docs/CLOUD-ARCHIVE.md), runs at https://github.com/lovelaceaml-hub/browser-shield/actions
- **Latest review:** [docs/reviews/2026-11-03-review.md](docs/reviews/2026-11-03-review.md)
- **Storage (Google Drive, Mac links):** [Browser Shield Storage](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield): canonical emergency archive output and the WATV Media sermon catalog/archive.
- **First WATV transcript:** [Faith and God’s Will, clean reading Word](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield/watvmedia.org/Faith_and_God%E2%80%99s_Will_-_YouTube_Captions_-_Clean_Reading.docx)
- **Status:** Rebuild in progress. Emergency archives are complete for Ahnsahnghong, Jerusalem Mother, Church of God Wiki, and static watvmedia material. The live WATV Media Sermon listing now has a verified 551-unit catalog; 31 public-caption sets and 21 local-Whisper fallback sets are complete, including [The Shout of Joshua; polished manuscript](file:///Users/anthony/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My%20Drive/Automation/Browser%20Shield/watvmedia.org/The_Shout_of_Joshua_-_Whisper_Local_-_Polished_Manuscript.docx). The remaining 499 sermon entries are indexed and resumable; YouTube caption probing is paused after an IP rate-limit response and unresolved entries are not labeled captionless. Section 2 remains gated by the Section 1 reboot/review status.

## Architecture Overview

- **Core Engine:** TypeScript monorepo (`packages/core`)
- **Target Extensions:** macOS Safari Web Extension + Chrome MV3 Extension
- **Container App:** SwiftUI macOS app (`apps/macos-container`)
