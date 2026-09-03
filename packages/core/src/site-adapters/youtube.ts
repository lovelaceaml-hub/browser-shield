/**
 * YouTube Site Adapter
 * Hides YouTube Shorts & Playables, fast-forwards skipable ads, and restores native playback controls.
 */

export function isYouTubeAdActive(doc: Document = document): boolean {
  const player = doc.querySelector("#movie_player, .html5-video-player");
  if (player && (player.classList.contains("ad-showing") || player.classList.contains("ad-interrupting"))) {
    return true;
  }
  return Boolean(doc.querySelector(".ad-showing, .ad-interrupting"));
}

export function handleYouTubeVideoPlayback(doc: Document = document, wasAdActiveRef = { current: false }): void {
  const mainVideo = doc.querySelector<HTMLVideoElement>(".html5-main-video");
  if (!mainVideo) return;

  const isAd = isYouTubeAdActive(doc);

  if (isAd) {
    wasAdActiveRef.current = true;
    const skipBtn = doc.querySelector<HTMLButtonElement>(
      ".ytp-ad-skip-button, .ytp-ad-skip-button-modern, .ytp-skip-ad-button, .ytp-ad-skip-button-slot button"
    );
    if (skipBtn) {
      skipBtn.click();
    } else {
      mainVideo.muted = true;
      mainVideo.playbackRate = 16.0;
    }
  } else {
    // Normal video playback: restore speed and audio if an ad was playing or speed was stuck
    if (wasAdActiveRef.current || mainVideo.playbackRate > 4.0) {
      mainVideo.playbackRate = 1.0;
      mainVideo.muted = false;
      wasAdActiveRef.current = false;
    }
  }
}

export function enableYouTubeAdapter(): void {
  const wasAdActiveRef = { current: false };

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

    // 2. Safely handle video playback and ads
    handleYouTubeVideoPlayback(document, wasAdActiveRef);
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applyYouTubeFixes);
  } else {
    applyYouTubeFixes();
  }

  setInterval(applyYouTubeFixes, 1500);
}
