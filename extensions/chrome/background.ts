// Background Service Worker for Chrome MV3 extension
chrome.runtime.onInstalled.addListener(() => {
  console.log("[Browser Shield] Extension installed and background worker active.");
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === "PING") {
    sendResponse({ ok: true });
  }
  return true;
});
