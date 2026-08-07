// Background Service Worker for Chrome MV3 extension
chrome.runtime.onInstalled.addListener(() => {
  console.log("[Browser Shield] Extension installed and background worker active.");
});
