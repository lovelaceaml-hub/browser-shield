/**
 * Page Capture to Word / Markdown Module
 * Extracts article text, headers, and images from the active webpage.
 */

import { extractArticle, ExtractedArticle } from '../compiler/extractor';
import { compileToMarkdown } from '../compiler/markdown';

export interface CapturedArticle {
  title: string;
  url: string;
  domain: string;
  capturedAt: string;
  content: string;
  ast?: ExtractedArticle;
  markdown?: string;
}

export function capturePageContent(): CapturedArticle {
  const url = typeof window !== 'undefined' ? window.location.href : '';
  const domain = typeof window !== 'undefined' ? window.location.hostname : '';
  const capturedAt = new Date().toLocaleString();

  let ast: ExtractedArticle | undefined;
  let markdown: string | undefined;
  let title = 'Untitled Article';
  let content = '';

  if (typeof document !== 'undefined') {
    ast = extractArticle(document, url);
    markdown = compileToMarkdown(ast);
    title = ast.title || document.title || 'Untitled Article';
    content = ast.mainText || '';
  }

  return {
    title,
    url,
    domain,
    capturedAt,
    content: content.trim(),
    ast,
    markdown
  };
}

export function downloadCapturedArticleAsText(article: CapturedArticle): void {
  const textContent = article.markdown || `# ${article.title}\nURL: ${article.url}\nDomain: ${article.domain}\nCaptured: ${article.capturedAt}\n\n${article.content}`;
  const blob = new Blob([textContent], { type: 'text/markdown' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${article.title.replace(/[^a-z0-9]/gi, '_')}.md`;
  a.click();
}
