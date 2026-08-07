/**
 * Context Menu Protection Module
 * Restores right-click context menus on images, text, and media elements.
 */

export function enableContextMenuProtection(): void {
  // Capture right-click event before hostile page scripts can cancel it
  window.addEventListener(
    "contextmenu",
    (e: MouseEvent) => {
      // Stop the event propagation to prevent hostile page handlers from running stopPropagation() or return false
      e.stopPropagation();
    },
    { capture: true }
  );

  const clearHandlers = () => {
    if (document.body) {
      document.body.oncontextmenu = null;
    }
    document.oncontextmenu = null;
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", clearHandlers);
  } else {
    clearHandlers();
  }
}
