/**
 * URL Link Tracking Protection Module
 * Strips tracking parameters (utm_*, fbclid, gclid, mc_eid, ref) and suppresses ping attributes.
 */

export const TRACKING_PARAMS = [
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "utm_id",
  "fbclid",
  "gclid",
  "msclkid",
  "mc_eid",
  "yclid",
  "_hsenc",
  "_hsmi",
  "mkt_tok"
];

/**
 * Strips known tracking parameters from a given URL string.
 */
export function cleanUrl(urlString: string): string {
  try {
    const base = typeof window !== "undefined" && window.location ? window.location.href : "https://localhost";
    const url = new URL(urlString, base);
    let modified = false;

    TRACKING_PARAMS.forEach((param) => {
      if (url.searchParams.has(param)) {
        url.searchParams.delete(param);
        modified = true;
      }
    });

    return modified ? url.toString() : urlString;
  } catch {
    return urlString;
  }
}

export function enableTrackingProtection(): void {
  // 1. Clean link hrefs on click
  window.addEventListener(
    "click",
    (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;

      const anchor = target.closest("a");
      if (anchor && anchor.href) {
        // Strip tracking parameters from link target
        const cleaned = cleanUrl(anchor.href);
        if (cleaned !== anchor.href) {
          anchor.href = cleaned;
        }

        // Remove ping attribute if present
        if (anchor.hasAttribute("ping")) {
          anchor.removeAttribute("ping");
        }
      }
    },
    { capture: true }
  );

  // 2. Remove ping attributes from existing elements
  const cleanPingAttributes = () => {
    const pingAnchors = document.querySelectorAll("a[ping]");
    pingAnchors.forEach((el) => el.removeAttribute("ping"));
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", cleanPingAttributes);
  } else {
    cleanPingAttributes();
  }
}
