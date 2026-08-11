export interface MediaSettings {
  enableHotkeys: boolean;
  nativeControlsHover: boolean;
  rememberVolume: boolean;
  savedVolume?: number;
}

export interface RedirectRule {
  id: string;
  pattern: string; // e.g. "reddit.com" or "news.ycombinator.com"
  target: string;  // e.g. "old.reddit.com"
  enabled: boolean;
}

export interface FeatureSettings {
  restoreSelection: boolean;
  protectContextMenu: boolean;
  stopAutoplay: boolean;
  stripTrackingLinks: boolean;
  protectModifierLinks: boolean;
  enableMediaSuite: boolean;
  enableElementHiding: boolean;
  enableCustomCode: boolean;
  enableRedirects: boolean;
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
  hiddenSelectors?: string[];
  customCss?: string;
  customJs?: string;
  mediaSettings?: Partial<MediaSettings>;
}

export interface CrawlItemConfig {
  id: string;
  url: string;
  title: string;
  status: 'pending' | 'crawling' | 'completed' | 'failed';
  depth?: number;
  error?: string;
  addedAt: string;
}

export interface CrawlJobConfig {
  id: string;
  url: string;
  title: string;
  mode: 'category' | 'links' | 'domain';
  status: 'pending' | 'crawling' | 'completed' | 'failed';
  depth: number;
  maxDepth?: number;
  addedAt: string;
  items: CrawlItemConfig[];
  discoveredLinks?: string[];
  error?: string;
}

export interface TranscriptionJobConfig {
  id: string;
  url: string;
  title: string;
  status: 'pending' | 'downloading' | 'transcribing' | 'completed' | 'failed';
  progress?: number;
  timestampedDocx?: string;
  cleanDocx?: string;
  addedAt: string;
  error?: string;
}

export interface SiteAdapterConfig {
  id: string;
  domainPattern: string;
  enabled: boolean;
  customSelectors?: {
    article?: string;
    remove?: string[];
  };
}

export interface MonitoredSiteConfig {
  id: string;
  url: string;
  title: string;
  intervalHours: number;
  lastCheckedAt?: string;
  newItemsFound?: number;
  enabled: boolean;
}

export interface StorageSchema {
  schemaVersion: number;
  globalSettings: FeatureSettings;
  presets: Record<string, Preset>;
  domainRules: Record<string, DomainRule>;
  redirectRules: RedirectRule[];
  crawlJobs: CrawlJobConfig[];
  transcriptionJobs: TranscriptionJobConfig[];
  siteAdapters: SiteAdapterConfig[];
  monitoredSites: MonitoredSiteConfig[];
}

export const DEFAULT_FEATURE_SETTINGS: FeatureSettings = {
  restoreSelection: true,
  protectContextMenu: true,
  stopAutoplay: true,
  stripTrackingLinks: true,
  protectModifierLinks: true,
  enableMediaSuite: true,
  enableElementHiding: true,
  enableCustomCode: true,
  enableRedirects: true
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
    settings: DEFAULT_FEATURE_SETTINGS
  },
  relaxed: {
    id: "relaxed",
    name: "Relaxed (Tracking & Selection Only)",
    settings: {
      restoreSelection: true,
      protectContextMenu: false,
      stopAutoplay: false,
      stripTrackingLinks: true,
      protectModifierLinks: false,
      enableMediaSuite: false,
      enableElementHiding: false,
      enableCustomCode: false,
      enableRedirects: false
    }
  }
};

export const DEFAULT_STORAGE_DATA: StorageSchema = {
  schemaVersion: 1,
  globalSettings: DEFAULT_FEATURE_SETTINGS,
  presets: BUILTIN_PRESETS,
  domainRules: {},
  redirectRules: [],
  crawlJobs: [],
  transcriptionJobs: [],
  siteAdapters: [],
  monitoredSites: []
};

