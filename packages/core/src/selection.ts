/**
 * Selection & Copy Protection Module
 * Restores CSS user-select and neutralizes hostile selectstart/copy/cut/paste prevention.
 */

export function enableSelectionProtection(): void {
  const STYLE_ID = "browser-shield-selection-style";

  // 1. Inject global CSS override to restore text selection without breaking interactive UI controls
  if (!document.getElementById(STYLE_ID)) {
    const styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    styleEl.textContent = `
      body, p, span, div, h1, h2, h3, h4, h5, h6, article, section, main, aside, li, td, th, blockquote, pre, code {
        -webkit-user-select: auto !important;
        -moz-user-select: auto !important;
        user-select: auto !important;
      }
      button, input, textarea, select, [role="button"], [role="slider"], video, audio, .ytp-progress-bar, .ytp-progress-bar * {
        -webkit-user-select: none !important;
        -moz-user-select: none !important;
        user-select: none !important;
      }
    `;
    (document.head || document.documentElement).appendChild(styleEl);
  }

  // 2. Intercept and stop cancellation on selectstart only
  // NOTE: Never intercept or stopPropagation on mousedown, mouseup, or mousemove,
  // because that stops clicks, dragging, sliders, and video scrubbers from receiving mouse events.
  const selectHandler = (e: Event) => {
    e.stopPropagation();
  };

  window.addEventListener("selectstart", selectHandler, { capture: true, passive: true });

  // 3. Clear existing inline event handlers that return false
  const unblockAttributes = () => {
    if (document.body) {
      document.body.onselectstart = null;
      document.body.oncopy = null;
      document.body.oncut = null;
    }
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", unblockAttributes);
  } else {
    unblockAttributes();
  }
}
