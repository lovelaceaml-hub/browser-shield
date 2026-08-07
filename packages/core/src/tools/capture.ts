/**
 * Page Capture to Word / Markdown Module
 * Extracts article text, headers, and images from the active webpage.
 */

export interface CapturedArticle {
  title: string;
  url: string;
  domain: string;
  capturedAt: string;
  content: string;
}

export function capturePageContent(): CapturedArticle {
  const title = document.title || "Untitled Article";
  const url = window.location.href;
  const domain = window.location.hostname;
  const capturedAt = new Date().toLocaleString();

  // Find main content container
  const articleEl = document.querySelector("article, main, .content, .post-content") || document.body;
  const clone = articleEl.cloneNode(true) as HTMLElement;

  // Remove scripts, styles, navs, footers
  clone.querySelectorAll("script, style, nav, footer, iframe, svg, button").forEach((el) => el.remove());

  const content = clone.innerText || clone.textContent || "";

  return {
    title,
    url,
    domain,
    capturedAt,
    content: content.trim()
  };
}

export function downloadCapturedArticleAsText(article: CapturedArticle): void {
  const textContent = `# ${article.title}\nURL: ${article.url}\nDomain: ${article.domain}\nCaptured: ${article.capturedAt}\n\n${article.content}`;
  const blob = new Blob([textContent], { type: "text/markdown" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${article.title.replace(/[^a-z0-9]/gi, "_")}.md`;
  a.click();
}
