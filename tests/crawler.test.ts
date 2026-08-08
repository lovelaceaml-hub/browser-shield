import { describe, it, expect, beforeEach } from 'vitest';
import {
  normalizeUrl,
  isValidArticleLink,
  extractCategoryLinks,
  createCategoryCrawlJob
} from '../packages/core/src/crawler/category-crawler';
import { scanOpenTabs, scanDomSelection } from '../packages/core/src/crawler/link-scanner';
import { DomainArchiver } from '../packages/core/src/crawler/domain-archiver';
import { CrawlQueue } from '../packages/core/src/crawler/queue';

describe('Category Crawler (Mode 1)', () => {
  it('normalizes relative URLs and strips fragments cleanly', () => {
    const base = 'https://example.com/blog/page-1';
    expect(normalizeUrl('/article/123#section-1', base)).toBe('https://example.com/article/123');
    expect(normalizeUrl('https://example.com/article/456', base)).toBe('https://example.com/article/456');
    expect(normalizeUrl('javascript:void(0)', base)).toBeNull();
    expect(normalizeUrl('mailto:user@example.com', base)).toBeNull();
    expect(normalizeUrl('#top', base)).toBeNull();
  });

  it('validates article links and filters binary assets and external domains', () => {
    const base = 'https://news.example.com';
    expect(isValidArticleLink('https://news.example.com/world/news-1', base)).toBe(true);
    expect(isValidArticleLink('https://news.example.com/assets/logo.png', base)).toBe(false);
    expect(isValidArticleLink('https://external.com/article', base, { allowExternal: false })).toBe(false);
    expect(isValidArticleLink('https://external.com/article', base, { allowExternal: true })).toBe(true);
  });

  it('extracts unique valid category links from DOM element', () => {
    const mockContainer = {
      querySelectorAll: (selector: string) => {
        if (selector.includes('a[href]')) {
          return [
            { getAttribute: (attr: string) => (attr === 'href' ? '/article-1' : null), href: 'https://news.com/article-1' },
            { getAttribute: (attr: string) => (attr === 'href' ? '/article-2' : null), href: 'https://news.com/article-2' },
            { getAttribute: (attr: string) => (attr === 'href' ? '/article-1' : null), href: 'https://news.com/article-1' }, // duplicate
            { getAttribute: (attr: string) => (attr === 'href' ? '/file.pdf' : null), href: 'https://news.com/file.pdf' } // asset
          ];
        }
        return [];
      }
    };

    const links = extractCategoryLinks(mockContainer, 'https://news.com');
    expect(links).toEqual(['https://news.com/article-1', 'https://news.com/article-2']);
  });

  it('constructs a valid Category CrawlJob structure', () => {
    const links = ['https://news.com/article-1', 'https://news.com/article-2'];
    const job = createCategoryCrawlJob('https://news.com/category', 'News Category', links);

    expect(job.mode).toBe('category');
    expect(job.status).toBe('pending');
    expect(job.depth).toBe(0);
    expect(job.items.length).toBe(2);
    expect(job.items[0].url).toBe('https://news.com/article-1');
    expect(job.items[0].status).toBe('pending');
  });
});

describe('Link Scanner (Mode 2)', () => {
  it('scans open browser tabs and filters internal chrome:// pages', () => {
    const mockTabs = [
      { id: 1, url: 'https://example.com/doc-1', title: 'Doc 1' },
      { id: 2, url: 'chrome://settings', title: 'Settings' },
      { id: 3, url: 'https://example.com/doc-2', title: 'Doc 2' },
      { id: 4, url: 'https://example.com/doc-1', title: 'Doc 1 Duplicate' }
    ];

    const job = scanOpenTabs(mockTabs, { filterDuplicates: true });
    expect(job.mode).toBe('links');
    expect(job.items.length).toBe(2);
    expect(job.items[0].url).toBe('https://example.com/doc-1');
    expect(job.items[1].url).toBe('https://example.com/doc-2');
  });

  it('scans DOM selection links and creates batch queue item', () => {
    const mockSelectionContainer = {
      querySelectorAll: (sel: string) => [
        { getAttribute: () => '/selected-link-1', href: 'https://site.com/selected-link-1', textContent: 'Link 1' },
        { getAttribute: () => '/selected-link-2', href: 'https://site.com/selected-link-2', textContent: 'Link 2' }
      ]
    };

    const job = scanDomSelection(mockSelectionContainer, 'https://site.com');
    expect(job.mode).toBe('links');
    expect(job.items.length).toBe(2);
    expect(job.items[0].title).toBe('Link 1');
  });
});

describe('Background Domain Archiver (Mode 3)', () => {
  it('enforces depth limit and tracks visited URLs set', () => {
    const archiver = new DomainArchiver();
    const startUrl = 'https://docs.site.com/v1/';
    const job = archiver.createDomainJob(startUrl, 'Docs V1', { maxDepth: 2 });

    expect(job.mode).toBe('domain');
    expect(archiver.isVisited('https://docs.site.com/v1/')).toBe(true);

    const mockContainerAtMaxDepth = {
      querySelectorAll: () => [
        { getAttribute: () => '/v1/sub-page', href: 'https://docs.site.com/v1/sub-page' }
      ]
    };

    // At depth 2 (>= maxDepth), discovery returns empty array
    const discovered = archiver.discoverDomainLinks(mockContainerAtMaxDepth, startUrl, 2, { maxDepth: 2 });
    expect(discovered).toEqual([]);

    // At depth 0 (< maxDepth), discovery returns new link
    const discoveredLevel1 = archiver.discoverDomainLinks(mockContainerAtMaxDepth, startUrl, 0, { maxDepth: 2 });
    expect(discoveredLevel1).toEqual(['https://docs.site.com/v1/sub-page']);

    archiver.expandJobWithDiscovered(job, discoveredLevel1, 0);
    expect(job.items.length).toBe(2);
    expect(job.items[1].depth).toBe(1);
  });
});

describe('CrawlQueue State Machine', () => {
  let queue: CrawlQueue;

  beforeEach(() => {
    queue = new CrawlQueue();
  });

  it('adds job and performs state transitions across items', async () => {
    const job = createCategoryCrawlJob('https://cat.com', 'Cat Title', ['https://cat.com/1', 'https://cat.com/2']);
    await queue.addJob(job);

    expect(queue.getAllJobs().length).toBe(1);

    const pending = queue.getNextPendingItem();
    expect(pending).not.toBeNull();
    expect(pending?.item.url).toBe('https://cat.com/1');

    // Update first item to completed
    await queue.updateItemStatus(job.id, job.items[0].id, 'completed', { title: 'Extracted 1' });
    expect(queue.getJob(job.id)?.status).toBe('crawling');

    // Update second item to completed -> job becomes completed
    await queue.updateItemStatus(job.id, job.items[1].id, 'completed', { title: 'Extracted 2' });
    expect(queue.getJob(job.id)?.status).toBe('completed');
  });

  it('removes job and clears queue properly', async () => {
    const job = createCategoryCrawlJob('https://cat.com', 'Cat Title', ['https://cat.com/1']);
    await queue.addJob(job);

    await queue.removeJob(job.id);
    expect(queue.getAllJobs().length).toBe(0);

    await queue.addJob(job);
    await queue.clear();
    expect(queue.getAllJobs().length).toBe(0);
  });
});
