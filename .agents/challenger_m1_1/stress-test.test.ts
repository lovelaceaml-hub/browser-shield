import { describe, it, expect } from 'vitest';
import {
  normalizeUrl,
  isValidArticleLink,
  extractCategoryLinks,
  createCategoryCrawlJob
} from '../../packages/core/src/crawler/category-crawler';
import { scanOpenTabs, scanDomSelection } from '../../packages/core/src/crawler/link-scanner';
import { DomainArchiver } from '../../packages/core/src/crawler/domain-archiver';
import { CrawlQueue } from '../../packages/core/src/crawler/queue';
import { extractArticle } from '../../packages/core/src/compiler/extractor';
import { compileToMarkdown } from '../../packages/core/src/compiler/markdown';

describe('Empirical Challenge Battery - M1 Core Crawler & Extractor', () => {

  describe('Bug Finding 1: Whitespace-only href URL normalization flaw', () => {
    it('demonstrates normalizeUrl returning baseUrl for whitespace-only href', () => {
      const base = 'https://example.com/blog/article-1';

      // Bug: '   ' is not falsy in JS (`!href` is false), so trim() yields '', which resolves to base URL!
      const normalizedWs = normalizeUrl('   ', base);
      console.log('normalizeUrl("   ") result:', normalizedWs);
      expect(normalizedWs).toBeNull();
    });

    it('demonstrates Case-Sensitivity flaw in scheme filtering', () => {
      const base = 'https://example.com/blog/article-1';

      // Bug: scheme check trimmed.startsWith('javascript:') is case-sensitive!
      // 'JAVASCRIPT:void(0)' fails startsWith('javascript:') check
      const normalizedJsUpper = normalizeUrl('JAVASCRIPT:alert(1)', base);
      console.log('normalizeUrl("JAVASCRIPT:alert(1)") result:', normalizedJsUpper);
      expect(normalizedJsUpper).toBeNull();
    });
  });

  describe('Bug Finding 2: Category Crawler Fallback Selector Bleed', () => {
    it('demonstrates extractCategoryLinks leaking non-article/footer links when article selector matches', () => {
      const mockContainer = {
        querySelectorAll: (selector: string) => {
          if (selector === 'article a[href]') {
            return [
              { getAttribute: () => '/article-101', href: 'https://news.com/article-101' }
            ];
          }
          if (selector === 'a[href]') {
            return [
              { getAttribute: () => '/article-101', href: 'https://news.com/article-101' },
              { getAttribute: () => '/about-us', href: 'https://news.com/about-us' },
              { getAttribute: () => '/privacy', href: 'https://news.com/privacy' },
              { getAttribute: () => '/contact', href: 'https://news.com/contact' }
            ];
          }
          return [];
        }
      };

      const links = extractCategoryLinks(mockContainer, 'https://news.com');
      console.log('Extracted links despite article container present:', links);

      // Desired category crawler behavior: if article container has links, only return article container links!
      // Actual behavior: returns article link PLUS footer/nav links (/about-us, /privacy, /contact)
      expect(links).toEqual(['https://news.com/article-101']);
    });
  });

  describe('Bug Finding 3: Metadata HTML Entity Unescaping Flaw', () => {
    it('demonstrates unescaped HTML entities in extracted title and metadata', () => {
      const html = `
        <!DOCTYPE html>
        <html>
        <head>
          <meta property="og:title" content="AT&amp;T &quot;Earnings&quot; &lt;Report&gt;" />
          <meta name="author" content="Jane &amp; John Doe" />
        </head>
        <body><article><h1>Title</h1><p>Content</p></article></body>
        </html>
      `;

      const article = extractArticle(html, 'https://example.com/post');
      console.log('Extracted title:', JSON.stringify(article.title));
      console.log('Extracted author:', JSON.stringify(article.author));

      expect(article.title).toBe('AT&T "Earnings" <Report>');
      expect(article.author).toBe('Jane & John Doe');
    });
  });

  describe('Bug Finding 4: String Extractor Regex Failure on Unclosed HTML Tags & Multiple Articles', () => {
    it('demonstrates tagRegex ignoring unclosed <p> tags in string mode', () => {
      const htmlWithUnclosedP = `
        <article>
          <h1>Article Title</h1>
          <p>Paragraph 1 text here.
          <p>Paragraph 2 text here.
        </article>
      `;

      const article = extractArticle(htmlWithUnclosedP, 'https://example.com/unclosed');
      console.log('Extracted nodes for unclosed <p>:', article.nodes);
      console.log('Extracted mainText:', JSON.stringify(article.mainText));

      expect(article.nodes.some(n => n.type === 'paragraph' && n.text?.includes('Paragraph 1'))).toBe(true);
      expect(article.nodes.some(n => n.type === 'paragraph' && n.text?.includes('Paragraph 2'))).toBe(true);
    });

    it('demonstrates string extractor truncating on multiple <article> tags', () => {
      const htmlMultipleArticles = `
        <html>
        <body>
          <article class="teaser">
            <h2>Teaser Headline</h2>
            <p>Teaser paragraph</p>
          </article>
          <article class="main-content">
            <h1>Main Article Headline</h1>
            <p>Main article body paragraph 1</p>
            <p>Main article body paragraph 2</p>
          </article>
        </body>
        </html>
      `;

      const article = extractArticle(htmlMultipleArticles, 'https://example.com/multi-article');
      console.log('Extracted title from multi-article HTML:', article.title);
      console.log('Extracted nodes from multi-article HTML:', article.nodes);

      // The regex match /<article\b[^>]*>([\s\S]*?)<\/article>/i matches ONLY the first teaser article!
      expect(article.mainText).toContain('Main article body paragraph 1');
    });
  });

  describe('Bug Finding 5: Frontmatter Serialization with Special Characters', () => {
    it('verifies compileToMarkdown handling of quotes and newlines in metadata', () => {
      const article = {
        title: 'Title with "Quotes" and\nNewline',
        domain: 'example.com',
        url: 'https://example.com/page',
        timestamp: '2026-08-07T12:00:00Z',
        author: 'Author "The Great"',
        excerpt: 'Line 1\nLine 2',
        nodes: [{ type: 'paragraph' as const, text: 'Hello world' }],
        headings: [],
        images: [],
        lists: [],
        tables: [],
        mainText: 'Hello world'
      };

      const markdown = compileToMarkdown(article);
      console.log('Generated Markdown Frontmatter:\n' + markdown.substring(0, markdown.indexOf('---', 4) + 3));

      // JSON.stringify handles quotes and newlines: "Title with \"Quotes\" and\nNewline"
      expect(markdown).toContain('title: "Title with \\"Quotes\\" and\\nNewline"');
    });
  });

  describe('Verification: Robust Crawler & Domain Archiver Performance', () => {
    it('verifies DomainArchiver maxDepth enforcement & circular URL safety', () => {
      const archiver = new DomainArchiver();
      const startUrl = 'https://docs.example.com/';
      const job = archiver.createDomainJob(startUrl, 'Docs Root', { maxDepth: 2 });

      // Depth 0 -> Depth 1
      const disc1 = archiver.discoverDomainLinks({
        querySelectorAll: () => [
          { getAttribute: () => '/page-1', href: 'https://docs.example.com/page-1' },
          { getAttribute: () => '/page-2', href: 'https://docs.example.com/page-2' }
        ]
      }, startUrl, 0, { maxDepth: 2 });

      expect(disc1).toEqual(['https://docs.example.com/page-1', 'https://docs.example.com/page-2']);
      archiver.expandJobWithDiscovered(job, disc1, 0);

      // Depth 1 -> Depth 2
      const disc2 = archiver.discoverDomainLinks({
        querySelectorAll: () => [
          { getAttribute: () => '/page-1-1', href: 'https://docs.example.com/page-1-1' }
        ]
      }, 'https://docs.example.com/page-1', 1, { maxDepth: 2 });

      expect(disc2).toEqual(['https://docs.example.com/page-1-1']);
      archiver.expandJobWithDiscovered(job, disc2, 1);

      // Depth 2 (maxDepth reached) -> 0 discovered links
      const disc3 = archiver.discoverDomainLinks({
        querySelectorAll: () => [
          { getAttribute: () => '/page-1-1-1', href: 'https://docs.example.com/page-1-1-1' }
        ]
      }, 'https://docs.example.com/page-1-1', 2, { maxDepth: 2 });

      expect(disc3).toEqual([]);
    });
  });

});
