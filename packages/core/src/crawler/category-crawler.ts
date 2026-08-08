import { CrawlJob, CrawlItem, CategoryCrawlerOptions } from './types';

const ASSET_EXTENSION_REGEX = /\.(jpg|jpeg|png|gif|webp|svg|css|js|json|pdf|zip|tar|gz|mp4|mp3|avi|mov|woff|woff2|ttf|eot)$/i;

export function normalizeUrl(href: string, baseUrl: string): string | null {
  if (!href) return null;
  const trimmed = href.trim();
  if (trimmed === '') return null;
  const lower = trimmed.toLowerCase();
  if (
    lower.startsWith('#') ||
    lower.startsWith('javascript:') ||
    lower.startsWith('mailto:') ||
    lower.startsWith('tel:') ||
    lower.startsWith('data:')
  ) {
    return null;
  }
  try {
    const resolved = new URL(trimmed, baseUrl);
    if (resolved.protocol !== 'http:' && resolved.protocol !== 'https:') {
      return null;
    }
    // Remove hash fragment for clean deduplication
    resolved.hash = '';
    return resolved.href;
  } catch {
    return null;
  }
}

export function isValidArticleLink(urlStr: string, baseUrlStr: string, options: CategoryCrawlerOptions = {}): boolean {
  try {
    const targetUrl = new URL(urlStr);
    const baseUrl = new URL(baseUrlStr);

    // Filter out binary/asset files
    if (ASSET_EXTENSION_REGEX.test(targetUrl.pathname)) {
      return false;
    }

    // Check external domain policy
    if (!options.allowExternal) {
      const allowedDomains = options.allowedDomains || [baseUrl.hostname];
      const isAllowed = allowedDomains.some((d) => targetUrl.hostname === d || targetUrl.hostname.endsWith('.' + d));
      if (!isAllowed) {
        return false;
      }
    }

    // Check exclude patterns
    if (options.excludePatterns && options.excludePatterns.length > 0) {
      for (const pattern of options.excludePatterns) {
        if (typeof pattern === 'string') {
          if (urlStr.includes(pattern)) return false;
        } else if (pattern instanceof RegExp) {
          if (pattern.test(urlStr)) return false;
        }
      }
    }

    return true;
  } catch {
    return false;
  }
}

export function extractCategoryLinks(
  container: { querySelectorAll: (selector: string) => any },
  baseUrl: string,
  options: CategoryCrawlerOptions = {}
): string[] {
  const selectors = options.linkSelectors && options.linkSelectors.length > 0
    ? options.linkSelectors
    : ['article a[href]', 'main a[href]', '.content a[href]', '.post-list a[href]', 'a[href]'];

  const discoveredSet = new Set<string>();
  const baseUrlNormalized = normalizeUrl(baseUrl, baseUrl);

  for (const selector of selectors) {
    const anchors = container.querySelectorAll(selector);
    for (let i = 0; i < anchors.length; i++) {
      const anchor = anchors[i];
      const rawHref = anchor.getAttribute ? anchor.getAttribute('href') : anchor.href;
      const normalized = normalizeUrl(rawHref, baseUrl);

      if (normalized && normalized !== baseUrlNormalized) {
        if (isValidArticleLink(normalized, baseUrl, options)) {
          discoveredSet.add(normalized);
          if (options.maxLinks && discoveredSet.size >= options.maxLinks) {
            break;
          }
        }
      }
    }
    if (discoveredSet.size > 0) {
      break;
    }
  }

  return Array.from(discoveredSet);
}

export function createCategoryCrawlJob(
  url: string,
  pageTitle: string,
  discoveredLinks: string[]
): CrawlJob {
  const timestamp = new Date().toISOString();
  const id = `job_cat_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;

  const items: CrawlItem[] = discoveredLinks.map((linkUrl, index) => {
    let fallbackTitle = `Item ${index + 1}`;
    try {
      const parsed = new URL(linkUrl);
      const pathSegments = parsed.pathname.split('/').filter(Boolean);
      if (pathSegments.length > 0) {
        fallbackTitle = pathSegments[pathSegments.length - 1].replace(/[-_]/g, ' ');
      }
    } catch {}

    return {
      id: `item_${Date.now()}_${index}_${Math.random().toString(36).substring(2, 5)}`,
      url: linkUrl,
      title: fallbackTitle,
      status: 'pending',
      depth: 1,
      addedAt: timestamp
    };
  });

  return {
    id,
    url,
    title: pageTitle || 'Category Crawl',
    mode: 'category',
    status: 'pending',
    depth: 0,
    addedAt: timestamp,
    items,
    discoveredLinks
  };
}
