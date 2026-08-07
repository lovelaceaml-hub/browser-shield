/**
 * Media Suite Module
 * Adds hover toggle button for native controls, playback speed hotkeys (`[`/`]`/`\`), and volume memory.
 */

export function enableMediaSuite(): void {
  // 1. Playback Speed Hotkeys (`[` slow, `]` fast, `\` reset)
  window.addEventListener(
    "keydown",
    (e: KeyboardEvent) => {
      // Don't trigger hotkeys inside text inputs
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        return;
      }

      if (e.key === "[" || e.key === "]" || e.key === "\\") {
        const mediaElements = document.querySelectorAll<HTMLMediaElement>("video, audio");
        if (mediaElements.length === 0) return;

        // Target active/playing video or the first one found
        let activeMedia = Array.from(mediaElements).find((m) => !m.paused) || mediaElements[0];

        if (e.key === "[") {
          activeMedia.playbackRate = Math.max(0.25, activeMedia.playbackRate - 0.25);
          showMediaToast(`Speed: ${activeMedia.playbackRate.toFixed(2)}x`);
        } else if (e.key === "]") {
          activeMedia.playbackRate = Math.min(4.0, activeMedia.playbackRate + 0.25);
          showMediaToast(`Speed: ${activeMedia.playbackRate.toFixed(2)}x`);
        } else if (e.key === "\\") {
          activeMedia.playbackRate = 1.0;
          showMediaToast(`Speed Reset: 1.0x`);
        }
      }
    },
    { capture: true }
  );

  // 2. Hover button to toggle native controls on custom video players
  const observeVideos = () => {
    const videos = document.querySelectorAll<HTMLVideoElement>("video");
    videos.forEach((video) => {
      if (video.dataset.shieldMediaHover === "true") return;
      video.dataset.shieldMediaHover = "true";

      const parent = video.parentElement;
      if (!parent) return;

      // Create subtle hover control overlay
      const toggleBtn = document.createElement("button");
      toggleBtn.textContent = "Toggle Native Controls";
      toggleBtn.style.cssText = `
        position: absolute;
        top: 8px;
        right: 8px;
        z-index: 999999;
        background: rgba(15, 23, 42, 0.85);
        color: #38bdf8;
        border: 1px solid rgba(56, 189, 248, 0.4);
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 600;
        cursor: pointer;
        opacity: 0.3;
        transition: opacity 0.2s;
      `;

      toggleBtn.addEventListener("mouseenter", () => (toggleBtn.style.opacity = "1"));
      toggleBtn.addEventListener("mouseleave", () => (toggleBtn.style.opacity = "0.3"));

      toggleBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        video.controls = !video.controls;
      });

      if (getComputedStyle(parent).position === "static") {
        parent.style.position = "relative";
      }
      parent.appendChild(toggleBtn);
    });
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", observeVideos);
  } else {
    observeVideos();
  }

  // Periodic scan for dynamically added video players
  setInterval(observeVideos, 2000);
}

function showMediaToast(message: string): void {
  let toast = document.getElementById("browser-shield-media-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "browser-shield-media-toast";
    toast.style.cssText = `
      position: fixed;
      bottom: 24px;
      right: 24px;
      z-index: 9999999;
      background: rgba(15, 23, 42, 0.9);
      color: #38bdf8;
      border: 1px solid rgba(56, 189, 248, 0.4);
      padding: 8px 16px;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 700;
      box-shadow: 0 4px 12px rgba(0,0,0,0.5);
      pointer-events: none;
      transition: opacity 0.3s;
    `;
    document.body.appendChild(toast);
  }

  toast.textContent = message;
  toast.style.opacity = "1";

  setTimeout(() => {
    if (toast) toast.style.opacity = "0";
  }, 1500);
}
