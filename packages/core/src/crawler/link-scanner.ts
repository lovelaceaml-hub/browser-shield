import { CrawlJob, CrawlItem, LinkScannerOptions } from './types';
import { normalizeUrl } from './category-crawler';

export function scanOpenTabs(
  tabs: Array<{ id?: number; url?: string; title?: string }>,
  options: LinkScannerOptions = { filterDuplicates: true }
): CrawlJob {
  const timestamp = new Date().toISOString();
  const id = `job_tabs_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
  const seenUrls = new Set<string>();
  const items: CrawlItem[] = [];

  for (let i = 0; i < tabs.length; i++) {
    const tab = tabs[i];
    if (!tab.url) continue;

    const normalized = normalizeUrl(tab.url, tab.url);
    if (!normalized) continue;

    // Filter out internal extension/browser protocol pages
    if (normalized.startsWith('chrome://') || normalized.startsWith('about:') || normalized.startsWith('chrome-extension://')) {
      continue;
    }

    if (options.filterDuplicates) {
      if (seenUrls.has(normalized)) continue;
      seenUrls.add(normalized);
    }

    items.push({
      id: `item_tab_${tab.id || i}_${Date.now()}_${Math.random().toString(36).substring(2, 5)}`,
      url: normalized,
      title: tab.title || normalized,
      status: 'pending',
      depth: 0,
      addedAt: timestamp
    });
  }

  return {
    id,
    url: 'browser://tabs',
    title: `Multi-Tab Batch Queue (${items.length} tabs)`,
    mode: 'links',
    status: 'pending',
    depth: 0,
    addedAt: timestamp,
    items,
    discoveredLinks: items.map((it) => it.url)
  };
}

export function scanDomSelection(
  container: { querySelectorAll: (selector: string) => any },
  baseUrl: string,
  options: LinkScannerOptions = { filterDuplicates: true }
): CrawlJob {
  const timestamp = new Date().toISOString();
  const id = `job_sel_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
  const seenUrls = new Set<string>();
  const items: CrawlItem[] = [];

  const anchors = container.querySelectorAll('a[href]');
  for (let i = 0; i < anchors.length; i++) {
    const anchor = anchors[i];
    const rawHref = anchor.getAttribute ? anchor.getAttribute('href') : anchor.href;
    const normalized = normalizeUrl(rawHref, baseUrl);
    if (!normalized) continue;

    if (options.filterDuplicates) {
      if (seenUrls.has(normalized)) continue;
      seenUrls.add(normalized);
    }

    const anchorText = anchor.textContent ? anchor.textContent.trim() : '';
    const title = anchorText || normalized;

    items.push({
      id: `item_sel_${i}_${Date.now()}_${Math.random().toString(36).substring(2, 5)}`,
      url: normalized,
      title,
      status: 'pending',
      depth: 1,
      addedAt: timestamp
    });
  }

  return {
    id,
    url: baseUrl,
    title: `DOM Selection Links (${items.length} links)`,
    mode: 'links',
    status: 'pending',
    depth: 0,
    addedAt: timestamp,
    items,
    discoveredLinks: items.map((it) => it.url)
  };
}
