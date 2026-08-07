export interface FeatureSettings {
  restoreSelection: boolean;
  protectContextMenu: boolean;
  stopAutoplay: boolean;
  stripTrackingLinks: boolean;
  protectModifierLinks: boolean;
}

export interface Preset {
  id: string;
  name: string;
  settings: FeatureSettings;
}

export interface DomainRule {
  domain: string; // e.g. "example.com" or "*.github.com"
  enabled: boolean; // Master toggle for domain
  presetId?: string;
  overrides?: Partial<FeatureSettings>;
}

export interface StorageSchema {
  schemaVersion: number;
  globalSettings: FeatureSettings;
  presets: Record<string, Preset>;
  domainRules: Record<string, DomainRule>;
}

export const DEFAULT_FEATURE_SETTINGS: FeatureSettings = {
  restoreSelection: true,
  protectContextMenu: true,
  stopAutoplay: true,
  stripTrackingLinks: true,
  protectModifierLinks: true
};

export const BUILTIN_PRESETS: Record<string, Preset> = {
  default: {
    id: "default",
    name: "Default (Balanced)",
    settings: DEFAULT_FEATURE_SETTINGS
  },
  strict: {
    id: "strict",
    name: "Strict (All Features On)",
    settings: {
      restoreSelection: true,
      protectContextMenu: true,
      stopAutoplay: true,
      stripTrackingLinks: true,
      protectModifierLinks: true
    }
  },
  relaxed: {
    id: "relaxed",
    name: "Relaxed (Tracking & Selection Only)",
    settings: {
      restoreSelection: true,
      protectContextMenu: false,
      stopAutoplay: false,
      stripTrackingLinks: true,
      protectModifierLinks: false
    }
  }
};

export const DEFAULT_STORAGE_DATA: StorageSchema = {
  schemaVersion: 1,
  globalSettings: DEFAULT_FEATURE_SETTINGS,
  presets: BUILTIN_PRESETS,
  domainRules: {}
};
