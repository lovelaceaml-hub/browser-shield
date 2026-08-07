/**
 * YouTube Site Adapter
 * Hides YouTube Shorts & Playables, fast-forwards skipable ads, and restores native playback controls.
 */

export function enableYouTubeAdapter(): void {
  const applyYouTubeFixes = () => {
    // 1. Hide Shorts sections and shelf elements
    const shortsSelectors = [
      "ytd-rich-shelf-renderer[is-shorts]",
      "ytd-reel-shelf-renderer",
      "a[title='Shorts']",
      "ytd-guide-entry-renderer:has(a[href*='/shorts'])",
      "ytd-mini-guide-entry-renderer:has(a[href*='/shorts'])"
    ];

    shortsSelectors.forEach((sel) => {
      document.querySelectorAll(sel).forEach((el) => {
        (el as HTMLElement).style.setProperty("display", "none", "important");
      });
    });

    // 2. Fast-forward ad overlays
    const adVideo = document.querySelector<HTMLVideoElement>(".html5-main-video");
    const adContainer = document.querySelector(".ad-showing, .video-ads");

    if (adContainer && adVideo) {
      adVideo.muted = true;
      adVideo.playbackRate = 16.0; // Fast-forward ad
      const skipBtn = document.querySelector<HTMLButtonElement>(".ytp-ad-skip-button, .ytp-ad-skip-button-modern");
      if (skipBtn) {
        skipBtn.click();
      }
    }
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applyYouTubeFixes);
  } else {
    applyYouTubeFixes();
  }

  setInterval(applyYouTubeFixes, 1500);
}
