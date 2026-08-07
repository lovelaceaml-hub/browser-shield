/**
 * Custom CSS & JavaScript Snippets Module
 * Injects custom CSS at document_start and executes domain-scoped JS snippets.
 */

export function injectCustomCss(css: string): void {
  if (!css || !css.trim()) return;

  const STYLE_ID = "browser-shield-custom-css-style";
  let styleEl = document.getElementById(STYLE_ID) as HTMLStyleElement | null;

  if (!styleEl) {
    styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    (document.head || document.documentElement).appendChild(styleEl);
  }

  styleEl.textContent = css;
}

export function executeCustomJs(js: string): void {
  if (!js || !js.trim()) return;

  try {
    const fn = new Function(js);
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => fn());
    } else {
      fn();
    }
  } catch (err) {
    console.error("[Browser Shield] Custom JS Execution Error:", err);
  }
}
