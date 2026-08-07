import { DEFAULT_STORAGE_DATA, StorageSchema } from "./schema.js";

const STORAGE_KEY = "browser_shield_settings_v1";

/**
 * Loads settings from chrome.storage.local or browser.storage.local.
 * Falls back to DEFAULT_STORAGE_DATA if unset.
 */
export async function loadSettings(): Promise<StorageSchema> {
  return new Promise((resolve) => {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      chrome.storage.local.get([STORAGE_KEY], (result) => {
        if (result && result[STORAGE_KEY]) {
          resolve(result[STORAGE_KEY] as StorageSchema);
        } else {
          resolve(DEFAULT_STORAGE_DATA);
        }
      });
    } else {
      // In-memory / mock fallback for testing
      const stored = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
      if (stored) {
        try {
          resolve(JSON.parse(stored));
        } catch {
          resolve(DEFAULT_STORAGE_DATA);
        }
      } else {
        resolve(DEFAULT_STORAGE_DATA);
      }
    }
  });
}

/**
 * Saves settings schema into storage.
 */
export async function saveSettings(data: StorageSchema): Promise<void> {
  return new Promise((resolve) => {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      chrome.storage.local.set({ [STORAGE_KEY]: data }, () => {
        resolve();
      });
    } else {
      if (typeof localStorage !== "undefined") {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      }
      resolve();
    }
  });
}

/**
 * Exports current settings as a JSON string download.
 */
export function exportSettingsAsJson(data: StorageSchema): string {
  return JSON.stringify(data, null, 2);
}

/**
 * Parses and validates an imported JSON settings string.
 */
export function parseImportedSettingsJson(jsonStr: string): StorageSchema {
  const parsed = JSON.parse(jsonStr);
  if (!parsed || typeof parsed !== "object" || parsed.schemaVersion !== 1) {
    throw new Error("Invalid Browser Shield settings format (expected schemaVersion: 1)");
  }
  return parsed as StorageSchema;
}
