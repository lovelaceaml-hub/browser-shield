export type CrawlStatus = 'pending' | 'crawling' | 'completed' | 'failed';
export type CrawlMode = 'category' | 'links' | 'domain';

export interface CrawlItem {
  id: string;
  url: string;
  title: string;
  status: CrawlStatus;
  depth?: number;
  error?: string;
  extractedContent?: any;
  addedAt: string;
}

export interface CrawlJob {
  id: string;
  url: string;
  title: string;
  mode: CrawlMode;
  status: CrawlStatus;
  depth: number;
  maxDepth?: number;
  addedAt: string;
  items: CrawlItem[];
  discoveredLinks?: string[];
  error?: string;
}

export interface CategoryCrawlerOptions {
  maxLinks?: number;
  allowedDomains?: string[];
  allowExternal?: boolean;
  linkSelectors?: string[];
  excludePatterns?: (RegExp | string)[];
}

export interface LinkScannerOptions {
  allowExternal?: boolean;
  filterDuplicates?: boolean;
}

export interface DomainArchiverOptions {
  maxDepth: number;
  maxPages?: number;
  allowedPaths?: string[];
  excludePatterns?: (RegExp | string)[];
}
