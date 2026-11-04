/**
 * Pattern Redirects & Outbound Link Unwrapper Module
 * Unwraps exit links (out.site.com?url=...) and evaluates pattern domain redirects.
 */

import { RedirectRule } from "../../settings/src/schema.js";
import { matchesDomainPattern } from "../../settings/src/matcher.js";

/**
 * Returns the redirected URL for the first matching rule, or null.
 * A rule only fires when the host matches its pattern as a whole domain and
 * the host is not already on the target (prevents reddit.com -> old.reddit.com
 * from looping to old.old.reddit.com).
 */
export function resolveRedirect(currentUrl: string, rules: RedirectRule[]): string | null {
  let url: URL;
  try {
    url = new URL(currentUrl);
  } catch {
    return null;
  }
  const host = url.hostname.toLowerCase();
  for (const rule of rules || []) {
    if (!rule.enabled) continue;
    const pattern = (rule.pattern || "").trim().toLowerCase();
    let target: string;
    try {
      target = new URL(`https://${(rule.target || "").trim()}`).hostname.toLowerCase();
    } catch {
      continue;
    }
    if (!pattern || !target) continue;
    if (host === target || host.endsWith(`.${target}`)) continue;
    // Plain patterns cover subdomains too (m.reddit.com), as before.
    if (!matchesDomainPattern(host, pattern) && !host.endsWith(`.${pattern}`)) continue;
    const next = new URL(url.toString());
    next.hostname = target;
    const redirected = next.toString();
    if (redirected !== url.toString()) return redirected;
  }
  return null;
}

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

  // 1. Check domain pattern redirects
  const redirected = resolveRedirect(currentUrl, rules);
  if (redirected) {
    console.log(`[Browser Shield] Redirecting ${currentUrl} -> ${redirected}`);
    window.location.replace(redirected);
    return;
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
