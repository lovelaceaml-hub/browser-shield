/**
 * Pattern Redirects & Outbound Link Unwrapper Module
 * Unwraps exit links (out.site.com?url=...) and evaluates pattern domain redirects.
 */

import { RedirectRule } from "../../settings/src/schema.js";

/**
 * Extracts destination URL from common exit link tracking formats.
 */
export function unwrapExitUrl(urlString: string): string {
  try {
    const url = new URL(urlString);
    const redirectParams = ["url", "target", "dest", "destination", "u", "link", "goto", "out"];

    for (const param of redirectParams) {
      const val = url.searchParams.get(param);
      if (val && (val.startsWith("http://") || val.startsWith("https://"))) {
        return val;
      }
    }
  } catch {
    // Return original if parsing fails
  }
  return urlString;
}

export function enableRedirectEngine(rules: RedirectRule[]): void {
  const currentUrl = window.location.href;
  const currentHost = window.location.hostname;

  // 1. Check domain pattern redirects
  if (rules && rules.length > 0) {
    for (const rule of rules) {
      if (!rule.enabled) continue;
      if (currentHost.includes(rule.pattern)) {
        const redirected = currentUrl.replace(rule.pattern, rule.target);
        if (redirected !== currentUrl) {
          console.log(`[Browser Shield] Redirecting ${currentUrl} -> ${redirected}`);
          window.location.replace(redirected);
          return;
        }
      }
    }
  }

  // 2. Intercept and unwrap outbound exit links
  window.addEventListener(
    "click",
    (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;

      const anchor = target.closest("a");
      if (anchor && anchor.href) {
        const unwrapped = unwrapExitUrl(anchor.href);
        if (unwrapped !== anchor.href) {
          anchor.href = unwrapped;
        }
      }
    },
    { capture: true }
  );
}
