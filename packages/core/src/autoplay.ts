/**
 * Autoplay Protection Module
 * Intercepts media element play() calls before user interaction.
 */

export function enableAutoplayProtection(): void {
  let userHasInteracted = false;

  const markInteracted = () => {
    userHasInteracted = true;
    window.removeEventListener("click", markInteracted, true);
    window.removeEventListener("keydown", markInteracted, true);
    window.removeEventListener("touchstart", markInteracted, true);
  };

  window.addEventListener("click", markInteracted, { capture: true, passive: true });
  window.addEventListener("keydown", markInteracted, { capture: true, passive: true });
  window.addEventListener("touchstart", markInteracted, { capture: true, passive: true });

  // Patch HTMLMediaElement.prototype.play
  const originalPlay = HTMLMediaElement.prototype.play;

  HTMLMediaElement.prototype.play = function (this: HTMLMediaElement): Promise<void> {
    if (!userHasInteracted && (this.autoplay || !this.paused)) {
      this.pause();
      return Promise.reject(new DOMException("Autoplay blocked by Browser Shield", "NotAllowedError"));
    }
    return originalPlay.apply(this);
  };

  // Pause existing media elements with autoplay attribute set
  const pauseAutoplayElements = () => {
    const mediaList = document.querySelectorAll<HTMLMediaElement>("video, audio");
    mediaList.forEach((el) => {
      if (el.autoplay && !userHasInteracted) {
        el.autoplay = false;
        el.pause();
      }
    });
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", pauseAutoplayElements);
  } else {
    pauseAutoplayElements();
  }
}
