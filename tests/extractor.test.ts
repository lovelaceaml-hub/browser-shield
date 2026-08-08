import { describe, it, expect } from 'vitest';
import { extractArticle } from '../packages/core/src/compiler/extractor';
import { compileToMarkdown } from '../packages/core/src/compiler/markdown';
import { capturePageContent } from '../packages/core/src/tools/capture';

describe('Article Extractor (AST Parser)', () => {
  it('extracts metadata, heading hierarchy, paragraphs, lists, tables, and images while stripping noise', () => {
    const htmlFixture = `
      <!DOCTYPE html>
      <html>
      <head>
        <title>Original Document Title</title>
        <meta property="og:title" content="Extracted OG Title" />
        <meta property="article:published_time" content="2026-08-07T12:00:00Z" />
        <meta name="author" content="Jane Doe" />
        <meta name="description" content="This is an executive summary of the article." />
      </head>
      <body>
        <nav><a href="/home">Home Nav Link</a></nav>
        <header>Header Bar</header>

        <article>
          <h1>Extracted OG Title</h1>
          <p>This is the introduction paragraph of the article.</p>

          <h2>Key Findings</h2>
          <p>Here are the primary points:</p>
          <ul>
            <li>First key finding item</li>
            <li>Second key finding item</li>
          </ul>

          <h3>Data Breakdown</h3>
          <table>
            <thead>
              <tr><th>Metric</th><th>Value</th></tr>
            </thead>
            <tbody>
              <tr><td>Speed</td><td>100ms</td></tr>
              <tr><td>Accuracy</td><td>99.9%</td></tr>
            </tbody>
          </table>

          <figure>
            <img src="/images/chart.png" alt="Performance Chart" />
            <figcaption>Figure 1: Benchmark Chart</figcaption>
          </figure>

          <blockquote>
            "This is a notable quote inside a blockquote."
          </blockquote>

          <pre><code class="language-typescript">const x: number = 42;</code></pre>

          <div class="ad-container">Ad banner text to be removed</div>
          <div class="comments">User comment that should be stripped</div>
        </article>

        <footer>Footer Copyright Info</footer>
        <script>console.log('noise script');</script>
      </body>
      </html>
    `;

    const article = extractArticle(htmlFixture, 'https://example.com/posts/test-article');

    expect(article.title).toBe('Extracted OG Title');
    expect(article.domain).toBe('example.com');
    expect(article.timestamp).toBe('2026-08-07T12:00:00Z');
    expect(article.author).toBe('Jane Doe');
    expect(article.excerpt).toBe('This is an executive summary of the article.');

    // Check headings
    expect(article.headings).toHaveLength(3);
    expect(article.headings[0]).toEqual({ level: 1, text: 'Extracted OG Title' });
    expect(article.headings[1]).toEqual({ level: 2, text: 'Key Findings' });
    expect(article.headings[2]).toEqual({ level: 3, text: 'Data Breakdown' });

    // Check lists
    expect(article.lists).toHaveLength(1);
    expect(article.lists[0].ordered).toBe(false);
    expect(article.lists[0].items).toEqual(['First key finding item', 'Second key finding item']);

    // Check tables
    expect(article.tables).toHaveLength(1);
    expect(article.tables[0].headers).toEqual(['Metric', 'Value']);
    expect(article.tables[0].rows).toEqual([['Speed', '100ms'], ['Accuracy', '99.9%']]);

    // Check images
    expect(article.images).toHaveLength(1);
    expect(article.images[0].src).toBe('https://example.com/images/chart.png');
    expect(article.images[0].alt).toBe('Performance Chart');
    expect(article.images[0].caption).toBe('Figure 1: Benchmark Chart');

    // Check code blocks
    const codeNode = article.nodes.find((n) => n.type === 'code');
    expect(codeNode).toBeDefined();
    expect(codeNode?.language).toBe('typescript');
    expect(codeNode?.text?.trim()).toBe('const x: number = 42;');

    // Verify mainText excludes noise
    expect(article.mainText).not.toContain('Home Nav Link');
    expect(article.mainText).not.toContain('Ad banner text');
    expect(article.mainText).not.toContain('User comment that should be stripped');
    expect(article.mainText).not.toContain('Footer Copyright Info');
  });
});

describe('Markdown Compiler', () => {
  it('formats extracted article AST into clean GFM Markdown with YAML frontmatter', () => {
    const extractedArticle = {
      title: 'Sample Extracted Article',
      domain: 'test.com',
      url: 'https://test.com/sample',
      timestamp: '2026-08-07T15:00:00Z',
      author: 'John Smith',
      excerpt: 'A brief summary of sample article',
      nodes: [
        { type: 'heading' as const, level: 1, text: 'Sample Extracted Article' },
        { type: 'paragraph' as const, text: 'First paragraph text.' },
        { type: 'heading' as const, level: 2, text: 'Subhead 1' },
        { type: 'list' as const, ordered: true, items: ['Step 1', 'Step 2'] },
        { type: 'table' as const, headers: ['Col A', 'Col B'], rows: [['A1', 'B1']] },
        { type: 'blockquote' as const, text: 'A wise quote' },
        { type: 'code' as const, language: 'javascript', text: 'console.log("hello");' }
      ],
      headings: [{ level: 1, text: 'Sample Extracted Article' }, { level: 2, text: 'Subhead 1' }],
      images: [],
      lists: [{ ordered: true, items: ['Step 1', 'Step 2'] }],
      tables: [{ headers: ['Col A', 'Col B'], rows: [['A1', 'B1']] }],
      mainText: 'First paragraph text.\nStep 1\nStep 2\nA wise quote\nconsole.log("hello");'
    };

    const markdown = compileToMarkdown(extractedArticle);

    // Frontmatter checks
    expect(markdown).toContain('---');
    expect(markdown).toContain('title: "Sample Extracted Article"');
    expect(markdown).toContain('domain: "test.com"');
    expect(markdown).toContain('author: "John Smith"');

    // Body formatting checks
    expect(markdown).toContain('# Sample Extracted Article');
    expect(markdown).toContain('## Subhead 1');
    expect(markdown).toContain('1. Step 1');
    expect(markdown).toContain('2. Step 2');
    expect(markdown).toContain('| Col A | Col B |');
    expect(markdown).toContain('| A1 | B1 |');
    expect(markdown).toContain('> A wise quote');
    expect(markdown).toContain('```javascript');
  });
});

describe('Capture Tool Integration', () => {
  it('executes capturePageContent safely in test environment', () => {
    const result = capturePageContent();
    expect(result).toHaveProperty('title');
    expect(result).toHaveProperty('url');
    expect(result).toHaveProperty('domain');
    expect(result).toHaveProperty('capturedAt');
    expect(result).toHaveProperty('content');
  });
});
