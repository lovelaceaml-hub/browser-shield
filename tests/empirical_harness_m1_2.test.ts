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
import { extractArticle } from '../packages/core/src/compiler/extractor';
import { compileToMarkdown } from '../packages/core/src/compiler/markdown';
import { capturePageContent } from '../packages/core/src/tools/capture';

describe('Empirical Stress Harness M1.2 — Core Crawler & Article Extractor', () => {

  // -------------------------------------------------------------
  // 1. CONCURRENCY CONTROL & RACE CONDITIONS
  // -------------------------------------------------------------
  describe('Concurrency & Queue State Machine Stress Tests', () => {
    let queue: CrawlQueue;

    beforeEach(() => {
      queue = new CrawlQueue();
    });

    it('handles high-concurrency item status updates cleanly without state corruption', async () => {
      const links = Array.from({ length: 20 }, (_, i) => `https://example.com/article-${i + 1}`);
      const job = createCategoryCrawlJob('https://example.com/category', 'Stress Category', links);
      await queue.addJob(job);

      // Trigger 20 parallel status updates
      const updatePromises = job.items.map((item, idx) => {
        const status = idx % 2 === 0 ? 'completed' : 'failed';
        return queue.updateItemStatus(job.id, item.id, status, { content: `Item ${idx}` }, status === 'failed' ? 'Error' : undefined);
      });

      const results = await Promise.all(updatePromises);
      expect(results.every((r) => r === true)).toBe(true);

      const updatedJob = queue.getJob(job.id);
      expect(updatedJob).toBeDefined();
      expect(updatedJob?.items.length).toBe(20);
      
      const completedCount = updatedJob?.items.filter((i) => i.status === 'completed').length;
      const failedCount = updatedJob?.items.filter((i) => i.status === 'failed').length;
      expect(completedCount).toBe(10);
      expect(failedCount).toBe(10);

      // EMPIRICAL BUG CHECK: Check job status recalculation logic
      // When 10 items pass and 10 items fail (no items pending/crawling),
      // recalculateJobStatus sets job.status = 'crawling' instead of 'completed' or 'failed'!
      // We expect the job status NOT to remain stuck in 'crawling' when all items are done.
      expect(updatedJob?.status).not.toBe('crawling');
    });

    it('handles concurrent addJob, updateItemStatus, and removeJob requests', async () => {
      const job1 = createCategoryCrawlJob('https://test1.com', 'Job 1', ['https://test1.com/a']);
      const job2 = createCategoryCrawlJob('https://test2.com', 'Job 2', ['https://test2.com/b']);
      const job3 = createCategoryCrawlJob('https://test3.com', 'Job 3', ['https://test3.com/c']);

      await Promise.all([
        queue.addJob(job1),
        queue.addJob(job2),
        queue.addJob(job3)
      ]);

      expect(queue.getAllJobs().length).toBe(3);

      await Promise.all([
        queue.updateItemStatus(job1.id, job1.items[0].id, 'completed'),
        queue.removeJob(job2.id),
        queue.updateItemStatus(job3.id, job3.items[0].id, 'failed')
      ]);

      expect(queue.getAllJobs().length).toBe(2);
      expect(queue.getJob(job1.id)?.status).toBe('completed');
      expect(queue.getJob(job2.id)).toBeUndefined();
      expect(queue.getJob(job3.id)?.status).toBe('failed');
    });

    it('getNextPendingItem skips completed and failed jobs correctly', async () => {
      const job1 = createCategoryCrawlJob('https://site1.com', 'Job 1', ['https://site1.com/1']);
      const job2 = createCategoryCrawlJob('https://site2.com', 'Job 2', ['https://site2.com/2']);
      
      await queue.addJob(job1);
      await queue.addJob(job2);

      // Mark job1 item completed
      await queue.updateItemStatus(job1.id, job1.items[0].id, 'completed');
      expect(queue.getJob(job1.id)?.status).toBe('completed');

      const next = queue.getNextPendingItem();
      expect(next).not.toBeNull();
      expect(next?.job.id).toBe(job2.id);
      expect(next?.item.url).toBe('https://site2.com/2');
    });
  });

  // -------------------------------------------------------------
  // 2. QUEUE PERSISTENCE & STORAGE INTEGRATION
  // -------------------------------------------------------------
  describe('chrome.storage.local Persistence & Mock Integration', () => {
    let mockStorage: Record<string, any> = {};

    beforeEach(() => {
      mockStorage = {};
      // Mock chrome.storage.local API
      (globalThis as any).chrome = {
        storage: {
          local: {
            get: (keys: string[], cb: (result: any) => void) => {
              const res: Record<string, any> = {};
              keys.forEach((k) => { res[k] = mockStorage[k]; });
              setTimeout(() => cb(res), 5);
            },
            set: (data: Record<string, any>, cb?: () => void) => {
              Object.assign(mockStorage, data);
              if (cb) setTimeout(cb, 5);
            }
          }
        }
      };
    });

    it('persists CrawlJob to chrome.storage.local and reloads correctly', async () => {
      const queue = new CrawlQueue();
      const job = createCategoryCrawlJob('https://persist.com', 'Persist Job', ['https://persist.com/1']);
      await queue.addJob(job);

      expect(mockStorage['browser_shield_crawl_jobs']).toBeDefined();
      expect(mockStorage['browser_shield_crawl_jobs'].length).toBe(1);

      // Instantiate a new CrawlQueue instance to simulate extension reload/restart
      const newQueue = new CrawlQueue();
      const loadedJobs = await newQueue.load();

      expect(loadedJobs.length).toBe(1);
      expect(loadedJobs[0].id).toBe(job.id);
      expect(loadedJobs[0].url).toBe('https://persist.com');
    });

    it('handles non-array or corrupted storage data gracefully', async () => {
      mockStorage['browser_shield_crawl_jobs'] = "corrupted_string_not_an_array";

      const queue = new CrawlQueue();
      const loaded = await queue.load();
      expect(Array.isArray(loaded)).toBe(true);
      expect(loaded.length).toBe(0);
    });
  });

  // -------------------------------------------------------------
  // 3. DOM NOISE STRIPPING & EXTRACTOR PARSING
  // -------------------------------------------------------------
  describe('DOM Noise Stripping Stress Tests (DOM & String Modes)', () => {
    it('strips all standard and complex noise selectors in DOM mode', () => {
      const htmlWithNoise = `
        <!DOCTYPE html>
        <html>
        <head><title>Test Noise Stripping</title></head>
        <body>
          <header>
            <nav><a href="/home">Home Link</a></nav>
            <div>Top Banner Header</div>
          </header>
          <main>
            <article>
              <h1>Main Article Title</h1>
              <p>Main paragraph content that should be preserved.</p>

              <div class="ad-container">
                <span>Advertisement: Buy cheap stuff!</span>
                <script>var adCode = 123;</script>
              </div>

              <div class="sidebar">
                <h3>Sidebar Widget</h3>
                <p>Sidebar content</p>
              </div>

              <iframe src="https://ads.com/frame"></iframe>
              <svg><path d="M0 0h10v10H0z"/></svg>

              <h2>Section Heading</h2>
              <p>Second paragraph content.</p>

              <div class="comments">
                <div class="comment">User comment 1</div>
                <div class="comment">User comment 2</div>
              </div>

              <div class="social-share">
                <button>Share on Twitter</button>
                <button>Share on Facebook</button>
              </div>

              <div class="related-posts">
                <a href="/related">Related Post 1</a>
              </div>

              <form action="/subscribe">
                <input type="email" />
                <button type="submit">Subscribe</button>
              </form>

              <aside role="complementary">
                <p>Complementary info</p>
              </aside>
            </article>
          </main>
          <footer>
            <p>Copyright 2026</p>
          </footer>
        </body>
        </html>
      `;

      const article = extractArticle(htmlWithNoise, 'https://testsite.com/article');

      expect(article.title).toBe('Main Article Title');
      expect(article.mainText).toContain('Main paragraph content that should be preserved.');
      expect(article.mainText).toContain('Second paragraph content.');

      // Noise assertions
      expect(article.mainText).not.toContain('Buy cheap stuff!');
      expect(article.mainText).not.toContain('Home Link');
      expect(article.mainText).not.toContain('Top Banner Header');
      expect(article.mainText).not.toContain('Sidebar Widget');
      expect(article.mainText).not.toContain('User comment 1');
      expect(article.mainText).not.toContain('Share on Twitter');
      expect(article.mainText).not.toContain('Related Post 1');
      expect(article.mainText).not.toContain('Subscribe');
      expect(article.mainText).not.toContain('Copyright 2026');
      expect(article.mainText).not.toContain('Complementary info');
    });

    it('strips noise elements in string fallback mode (extractArticleFromString)', () => {
      const rawHtml = `
        <html>
        <head>
          <meta property="og:title" content="String Mode Article" />
        </head>
        <body>
          <nav>Nav links</nav>
          <article>
            <h1>String Mode Article</h1>
            <p>Clean body paragraph in string mode.</p>
            <script>console.log("bad script");</script>
            <style>.bad { color: red; }</style>
            <div class="ad-container">Ad banner</div>
            <div class="comments">Comment list</div>
          </article>
          <footer>Footer info</footer>
        </body>
        </html>
      `;

      const article = extractArticle(rawHtml, 'https://stringmode.com/test');
      expect(article.title).toBe('String Mode Article');
      expect(article.mainText).toContain('Clean body paragraph in string mode.');
      expect(article.mainText).not.toContain('Nav links');
      expect(article.mainText).not.toContain('bad script');
      expect(article.mainText).not.toContain('color: red');
      expect(article.mainText).not.toContain('Ad banner');
      expect(article.mainText).not.toContain('Comment list');
      expect(article.mainText).not.toContain('Footer info');
    });
  });

  // -------------------------------------------------------------
  // 4. MARKDOWN FRONTMATTER & ENTITY FORMATTING EDGE CASES
  // -------------------------------------------------------------
  describe('Markdown Frontmatter & Special Character Formatting Edge Cases', () => {
    it('escapes double quotes and special characters in YAML frontmatter safely', () => {
      const rawArticle = {
        title: 'Article with "Quotes" & Colon: A Detailed Analysis',
        domain: 'quotes-site.com',
        url: 'https://quotes-site.com/article?id=1&name="test"',
        timestamp: '2026-08-07T16:00:00Z',
        author: 'O\'Connor, "The Author" <author@test.com>',
        excerpt: 'Line 1\nLine 2 with "quotes" and: colons',
        nodes: [
          { type: 'paragraph' as const, text: 'Paragraph content.' }
        ],
        headings: [],
        images: [],
        lists: [],
        tables: [],
        mainText: 'Paragraph content.'
      };

      const markdown = compileToMarkdown(rawArticle);

      expect(markdown).toContain('---');
      expect(markdown).toContain('title: "Article with \\"Quotes\\" & Colon: A Detailed Analysis"');
      expect(markdown).toContain('domain: "quotes-site.com"');
      expect(markdown).toContain('author: "O\'Connor, \\"The Author\\" <author@test.com>"');
      expect(markdown).toContain('excerpt: "Line 1\\nLine 2 with \\"quotes\\" and: colons"');
      expect(markdown).toContain('---');
      expect(markdown).toContain('# Article with "Quotes" & Colon: A Detailed Analysis');
    });

    it('decodes HTML entities in extracted titles and metadata', () => {
      const htmlWithEntities = `
        <!DOCTYPE html>
        <html>
        <head>
          <meta property="og:title" content="Title &amp; &quot;Special&quot; &#39;Quotes&#39;" />
          <meta name="author" content="Ren&eacute;e &amp; Co." />
          <meta name="description" content="Summary &lt;2026&gt; &amp; &quot;More&quot;" />
        </head>
        <body>
          <article>
            <p>Body text.</p>
          </article>
        </body>
        </html>
      `;

      const article = extractArticle(htmlWithEntities, 'https://entities.com');

      // EMPIRICAL BUG CHECK: Does extractArticle decode HTML entities in og:title, author, excerpt?
      expect(article.title).toBe('Title & "Special" \'Quotes\'');
      expect(article.author).toBe('Renée & Co.');
      expect(article.excerpt).toBe('Summary <2026> & "More"');
    });

    it('avoids duplicating H1 header when article nodes already start with H1', () => {
      const articleData = {
        title: 'Main Title',
        domain: 'example.com',
        url: 'https://example.com/page',
        timestamp: '2026-08-07T00:00:00Z',
        nodes: [
          { type: 'heading' as const, level: 1, text: 'Main Title' },
          { type: 'paragraph' as const, text: 'Body paragraph' }
        ],
        headings: [{ level: 1, text: 'Main Title' }],
        images: [],
        lists: [],
        tables: [],
        mainText: 'Main Title\n\nBody paragraph'
      };

      const markdown = compileToMarkdown(articleData);
      const h1Count = (markdown.match(/^# Main Title$/gm) || []).length;
      expect(h1Count).toBe(1);
    });
  });

  // -------------------------------------------------------------
  // 5. LINK NORMALIZATION & LINK VALIDATION EDGE CASES
  // -------------------------------------------------------------
  describe('Link Normalization & Asset Filtering Edge Cases', () => {
    const base = 'https://example.com/news/index.html';

    it('handles empty and whitespace-only href strings correctly', () => {
      expect(normalizeUrl('', base)).toBeNull();
      // EMPIRICAL BUG CHECK: Does normalizeUrl("   ", base) return null?
      expect(normalizeUrl('   ', base)).toBeNull();
      expect(normalizeUrl('\t\n', base)).toBeNull();
    });

    it('handles fragment-only and non-http protocols correctly', () => {
      expect(normalizeUrl('#', base)).toBeNull();
      expect(normalizeUrl('#section-2', base)).toBeNull();
      expect(normalizeUrl('javascript:void(0)', base)).toBeNull();
      expect(normalizeUrl('mailto:support@example.com', base)).toBeNull();
      expect(normalizeUrl('tel:+18005550199', base)).toBeNull();
      expect(normalizeUrl('data:text/html,<h1>Hi</h1>', base)).toBeNull();
    });

    it('filters asset extensions case-insensitively (.PNG, .PDF, .ZIP)', () => {
      expect(isValidArticleLink('https://example.com/file.PDF', base)).toBe(false);
      expect(isValidArticleLink('https://example.com/image.PNG', base)).toBe(false);
      expect(isValidArticleLink('https://example.com/archive.ZIP', base)).toBe(false);
      expect(isValidArticleLink('https://example.com/video.MP4', base)).toBe(false);
      expect(isValidArticleLink('https://example.com/article-page', base)).toBe(true);
    });
  });

});
