/**
 * Instagram Site Adapter
 * Suppresses forced login prompts and modal popups.
 */

export function enableInstagramAdapter(): void {
  const applyInstagramFixes = () => {
    // 1. Remove login modal overlays
    const modals = document.querySelectorAll("div[role='dialog'], div[role='presentation']");
    modals.forEach((modal) => {
      if (modal.textContent && (modal.textContent.includes("Log In") || modal.textContent.includes("Sign Up"))) {
        (modal as HTMLElement).style.setProperty("display", "none", "important");
      }
    });

    // 2. Restore document scrollability
    document.body.style.setProperty("overflow", "auto", "important");
    document.documentElement.style.setProperty("overflow", "auto", "important");
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applyInstagramFixes);
  } else {
    applyInstagramFixes();
  }

  setInterval(applyInstagramFixes, 2000);
}
