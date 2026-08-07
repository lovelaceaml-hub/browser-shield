/**
 * Reddit Site Adapter
 * Removes annoying app install popups and overlay banners.
 */

export function enableRedditAdapter(): void {
  const applyRedditFixes = () => {
    // Hide app install banners and blur overlays
    const overlays = [
      "shreddit-async-loader[name='xstar_app_selector']",
      "shreddit-experience-tree[name='app_selector']",
      "div.top-nav-app-button",
      "xpromo-nsfw-blocking-modal"
    ];

    overlays.forEach((sel) => {
      document.querySelectorAll(sel).forEach((el) => {
        (el as HTMLElement).style.setProperty("display", "none", "important");
      });
    });

    document.body.style.setProperty("overflow", "auto", "important");
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applyRedditFixes);
  } else {
    applyRedditFixes();
  }

  setInterval(applyRedditFixes, 2000);
}
