/**
 * Selection & Copy Protection Module
 * Restores CSS user-select and neutralizes hostile selectstart/copy/cut/paste prevention.
 */

export function enableSelectionProtection(): void {
  const STYLE_ID = "browser-shield-selection-style";

  // 1. Inject global CSS override to restore text selection
  if (!document.getElementById(STYLE_ID)) {
    const styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    styleEl.textContent = `
      * {
        -webkit-user-select: text !important;
        -moz-user-select: text !important;
        -ms-user-select: text !important;
        user-select: text !important;
      }
    `;
    (document.head || document.documentElement).appendChild(styleEl);
  }

  // 2. Intercept and stop cancellation on selection/clipboard events
  const eventsToUnblock = ["selectstart", "selectionchange", "copy", "cut", "paste", "mousedown", "mouseup"];

  const handler = (e: Event) => {
    // Allow the event to continue natively without page scripts calling preventDefault()
    e.stopPropagation();
  };

  eventsToUnblock.forEach((eventName) => {
    window.addEventListener(eventName, handler, { capture: true, passive: true });
  });

  // 3. Clear existing inline event handlers that return false
  const unblockAttributes = () => {
    if (document.body) {
      document.body.onselectstart = null;
      document.body.oncopy = null;
      document.body.oncut = null;
      document.body.onpaste = null;
      document.body.onmousedown = null;
      document.body.onmouseup = null;
    }
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", unblockAttributes);
  } else {
    unblockAttributes();
  }
}
