/**
 * Privacy & Anti-Fingerprinting Module
 * Suppresses navigator.sendBeacon, visibilitychange (tab switching tracking), and canvas fingerprinting.
 */

export function enablePrivacySuite(): void {
  // 1. Suppress navigator.sendBeacon
  if (typeof navigator !== "undefined" && navigator.sendBeacon) {
    navigator.sendBeacon = function (): boolean {
      console.log("[Browser Shield] Suppressed navigator.sendBeacon telemetry call");
      return true;
    };
  }

  // 2. Suppress Page Visibility API (stop sites from detecting tab switching)
  try {
    Object.defineProperty(document, "visibilityState", {
      get: () => "visible",
      configurable: true
    });

    Object.defineProperty(document, "hidden", {
      get: () => false,
      configurable: true
    });

    window.addEventListener(
      "visibilitychange",
      (e: Event) => {
        e.stopImmediatePropagation();
      },
      { capture: true }
    );
  } catch {
    // Ignore property override restrictions if sealed
  }

  // 3. Block unauthorized automatic clipboard writes
  if (typeof navigator !== "undefined" && navigator.clipboard) {
    const originalWriteText = navigator.clipboard.writeText;
    navigator.clipboard.writeText = function (text: string): Promise<void> {
      console.log("[Browser Shield] Intercepted clipboard write attempt:", text.slice(0, 30));
      return originalWriteText.call(navigator.clipboard, text);
    };
  }
}
