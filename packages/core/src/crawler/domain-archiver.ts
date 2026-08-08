import { CrawlJob, CrawlItem, DomainArchiverOptions } from './types';
import { normalizeUrl, isValidArticleLink } from './category-crawler';

export class DomainArchiver {
  private visitedSet: Set<string> = new Set<string>();

  constructor(initialVisited?: string[]) {
    if (initialVisited) {
      initialVisited.forEach((url) => this.visitedSet.add(url));
    }
  }

  public getVisitedSet(): Set<string> {
    return this.visitedSet;
  }

  public isVisited(url: string): boolean {
    return this.visitedSet.has(url);
  }

  public markVisited(url: string): void {
    const normalized = normalizeUrl(url, url);
    if (normalized) {
      this.visitedSet.add(normalized);
    }
  }

  public createDomainJob(
    startUrl: string,
    title: string,
    options: DomainArchiverOptions
  ): CrawlJob {
    const timestamp = new Date().toISOString();
    const id = `job_dom_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`;
    const normalizedStart = normalizeUrl(startUrl, startUrl) || startUrl;

    this.markVisited(normalizedStart);

    const rootItem: CrawlItem = {
      id: `item_dom_0_${Date.now()}_${Math.random().toString(36).substring(2, 5)}`,
      url: normalizedStart,
      title: title || normalizedStart,
      status: 'pending',
      depth: 0,
      addedAt: timestamp
    };

    return {
      id,
      url: normalizedStart,
      title: title || `Domain Archive (${new URL(normalizedStart).hostname})`,
      mode: 'domain',
      status: 'pending',
      depth: 0,
      maxDepth: options.maxDepth,
      addedAt: timestamp,
      items: [rootItem],
      discoveredLinks: [normalizedStart]
    };
  }

  public discoverDomainLinks(
    container: { querySelectorAll: (selector: string) => any },
    currentUrl: string,
    currentDepth: number,
    options: DomainArchiverOptions
  ): string[] {
    if (currentDepth >= options.maxDepth) {
      return [];
    }

    const currentOrigin = new URL(currentUrl).origin;
    const discovered: string[] = [];
    const anchors = container.querySelectorAll('a[href]');

    for (let i = 0; i < anchors.length; i++) {
      const anchor = anchors[i];
      const rawHref = anchor.getAttribute ? anchor.getAttribute('href') : anchor.href;
      const normalized = normalizeUrl(rawHref, currentUrl);

      if (!normalized) continue;

      // Ensure domain match
      try {
        const linkUrlObj = new URL(normalized);
        if (linkUrlObj.origin !== currentOrigin) {
          continue;
        }

        // Check path filtering if specified
        if (options.allowedPaths && options.allowedPaths.length > 0) {
          const pathAllowed = options.allowedPaths.some((p) => linkUrlObj.pathname.startsWith(p));
          if (!pathAllowed) continue;
        }

        // Check general validity (no binary assets, regex exclusions)
        if (!isValidArticleLink(normalized, currentUrl, { excludePatterns: options.excludePatterns })) {
          continue;
        }

        // Check visited set
        if (this.visitedSet.has(normalized)) {
          continue;
        }

        this.visitedSet.add(normalized);
        discovered.push(normalized);

        if (options.maxPages && this.visitedSet.size >= options.maxPages) {
          break;
        }
      } catch {
        continue;
      }
    }

    return discovered;
  }

  public expandJobWithDiscovered(
    job: CrawlJob,
    discoveredUrls: string[],
    parentDepth: number
  ): CrawlJob {
    const timestamp = new Date().toISOString();
    const nextDepth = parentDepth + 1;

    const newItems: CrawlItem[] = discoveredUrls.map((url, idx) => {
      let fallbackTitle = url;
      try {
        const parsed = new URL(url);
        const pathSegments = parsed.pathname.split('/').filter(Boolean);
        if (pathSegments.length > 0) {
          fallbackTitle = pathSegments[pathSegments.length - 1].replace(/[-_]/g, ' ');
        }
      } catch {}

      return {
        id: `item_dom_${nextDepth}_${Date.now()}_${idx}_${Math.random().toString(36).substring(2, 5)}`,
        url,
        title: fallbackTitle,
        status: 'pending',
        depth: nextDepth,
        addedAt: timestamp
      };
    });

    job.items.push(...newItems);
    job.discoveredLinks = (job.discoveredLinks || []).concat(discoveredUrls);
    return job;
  }
}
