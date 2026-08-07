/**
 * Modifier Links Protection Module
 * Ensures Cmd-Click (metaKey) and Middle-Click (button 1) natively open links in a new tab without SPA interception.
 */

export function enableModifierLinkProtection(): void {
  window.addEventListener(
    "click",
    (e: MouseEvent) => {
      const isCmdClick = e.metaKey || e.ctrlKey;
      const isMiddleClick = e.button === 1;

      if (!isCmdClick && !isMiddleClick) return;

      const target = e.target as HTMLElement | null;
      if (!target) return;

      const anchor = target.closest("a");
      if (anchor && anchor.href && !anchor.href.startsWith("javascript:")) {
        // Prevent single-page apps from hijacking Cmd/Ctrl-click with custom JS routers
        e.stopPropagation();
      }
    },
    { capture: true }
  );
}
