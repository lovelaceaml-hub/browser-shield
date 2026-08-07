/**
 * Element Inspector & Banner Blocker Module
 * Highlights elements under cursor and generates stable CSS selectors for hiding.
 */

import { loadSettings, saveSettings } from "../../settings/src/storage.js";

export function applyHiddenSelectors(selectors: string[]): void {
  if (!selectors || selectors.length === 0) return;

  const STYLE_ID = "browser-shield-hidden-selectors-style";
  let styleEl = document.getElementById(STYLE_ID) as HTMLStyleElement | null;

  if (!styleEl) {
    styleEl = document.createElement("style");
    styleEl.id = STYLE_ID;
    (document.head || document.documentElement).appendChild(styleEl);
  }

  styleEl.textContent = `${selectors.join(",\n")} { display: none !important; }`;
}

/**
 * Generates a stable CSS selector for a target DOM element.
 */
export function generateSelector(element: HTMLElement): string {
  if (element.id) {
    return `#${CSS.escape(element.id)}`;
  }

  const path: string[] = [];
  let current: HTMLElement | null = element;

  while (current && current !== document.body && current !== document.documentElement) {
    let selector = current.tagName.toLowerCase();
    if (current.className && typeof current.className === "string") {
      const classes = current.className
        .trim()
        .split(/\s+/)
        .filter((c) => c && !c.startsWith("browser-shield"));
      if (classes.length > 0) {
        selector += `.${classes.map((c) => CSS.escape(c)).join(".")}`;
      }
    }
    path.unshift(selector);
    current = current.parentElement;
  }

  return path.join(" > ");
}

export function startElementInspector(): void {
  let activeOverlay: HTMLElement | null = null;
  let hoveredTarget: HTMLElement | null = null;

  const highlightElement = (e: MouseEvent) => {
    const target = e.target as HTMLElement | null;
    if (!target || target.id === "browser-shield-inspector-overlay") return;

    hoveredTarget = target;
    const rect = target.getBoundingClientRect();

    if (!activeOverlay) {
      activeOverlay = document.createElement("div");
      activeOverlay.id = "browser-shield-inspector-overlay";
      activeOverlay.style.cssText = `
        position: fixed;
        z-index: 99999999;
        background: rgba(239, 68, 68, 0.25);
        border: 2px solid #ef4444;
        pointer-events: none;
        box-sizing: border-box;
        transition: all 0.1s ease;
      `;
      document.body.appendChild(activeOverlay);
    }

    activeOverlay.style.top = `${rect.top}px`;
    activeOverlay.style.left = `${rect.left}px`;
    activeOverlay.style.width = `${rect.width}px`;
    activeOverlay.style.height = `${rect.height}px`;
  };

  const handlePick = async (e: MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();

    if (hoveredTarget) {
      const selector = generateSelector(hoveredTarget);
      const confirmHide = confirm(`Hide element matching selector?\n\n${selector}`);
      if (confirmHide) {
        const host = window.location.hostname;
        const schema = await loadSettings();

        const rule = schema.domainRules[host] || {
          domain: host,
          enabled: true,
          overrides: {},
          hiddenSelectors: []
        };

        rule.hiddenSelectors = rule.hiddenSelectors || [];
        if (!rule.hiddenSelectors.includes(selector)) {
          rule.hiddenSelectors.push(selector);
        }

        schema.domainRules[host] = rule;
        await saveSettings(schema);
        applyHiddenSelectors(rule.hiddenSelectors);
      }
    }

    cleanupInspector();
  };

  const cleanupInspector = () => {
    window.removeEventListener("mousemove", highlightElement, true);
    window.removeEventListener("click", handlePick, true);
    if (activeOverlay) {
      activeOverlay.remove();
      activeOverlay = null;
    }
  };

  window.addEventListener("mousemove", highlightElement, true);
  window.addEventListener("click", handlePick, true);
}
