export interface ArticleHeading {
  level: number;
  text: string;
}

export interface ArticleImage {
  src: string;
  alt: string;
  caption?: string;
}

export interface ArticleList {
  ordered: boolean;
  items: string[];
}

export interface ArticleTable {
  headers: string[];
  rows: string[][];
}

export interface ExtractedNode {
  type: 'heading' | 'paragraph' | 'image' | 'list' | 'table' | 'blockquote' | 'code';
  level?: number;
  text?: string;
  src?: string;
  alt?: string;
  caption?: string;
  ordered?: boolean;
  items?: string[];
  headers?: string[];
  rows?: string[][];
  language?: string;
}

export interface ExtractedArticle {
  title: string;
  domain: string;
  url: string;
  timestamp: string;
  author?: string;
  excerpt?: string;
  nodes: ExtractedNode[];
  headings: ArticleHeading[];
  images: ArticleImage[];
  lists: ArticleList[];
  tables: ArticleTable[];
  mainText: string;
}

const NOISE_SELECTORS = [
  'script',
  'style',
  'nav',
  'footer',
  'header',
  'aside',
  'iframe',
  'svg',
  'button',
  'noscript',
  'form',
  '.sidebar',
  '.comments',
  '.ad-container',
  '.ads',
  '.social-share',
  '[role="complementary"]',
  '[role="navigation"]',
  '.advertisement',
  '.related-posts'
];

const HTML_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  eacute: 'é',
  egrave: 'è',
  ecirc: 'ê',
  euml: 'ë',
  aacute: 'á',
  agrave: 'à',
  acirc: 'â',
  auml: 'ä',
  oacute: 'ó',
  ograve: 'ò',
  ocirc: 'ô',
  ouml: 'ö',
  iacute: 'í',
  igrave: 'ì',
  icirc: 'î',
  iuml: 'ï',
  uacute: 'ú',
  ugrave: 'ù',
  ucirc: 'û',
  uuml: 'ü',
  ntilde: 'ñ',
  ccedil: 'ç',
  Eacute: 'É',
  Egrave: 'È',
  Ecirc: 'Ê',
  Euml: 'Ë',
  Aacute: 'Á',
  Agrave: 'À',
  Acirc: 'Â',
  Auml: 'Ä',
  Oacute: 'Ó',
  Ograve: 'Ò',
  Ocirc: 'Ô',
  Ouml: 'Ö',
  Iacute: 'Í',
  Igrave: 'Ì',
  Icirc: 'Î',
  Iuml: 'Ï',
  Uacute: 'Ú',
  Ugrave: 'Ù',
  Ucirc: 'Û',
  Uuml: 'Ü',
  Ntilde: 'Ñ',
  Ccedil: 'Ç',
  copy: '©',
  reg: '®',
  trade: '™',
  mdash: '—',
  ndash: '–',
  hellip: '…',
  lsquo: '‘',
  rsquo: '’',
  ldquo: '“',
  rdquo: '”',
  bull: '•',
  euro: '€',
  pound: '£',
  yen: '¥'
};

function stripHtmlTags(str: string): string {
  if (!str) return '';
  return str
    .replace(/<[^>]*>/g, '')
    .replace(/&([a-zA-Z0-9]+);/g, (match, entity) => {
      return HTML_ENTITIES[entity] || match;
    })
    .replace(/&#(\d+);/g, (_, code) => String.fromCharCode(parseInt(code, 10)))
    .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
    .replace(/\s+/g, ' ')
    .trim();
}

function fixUnclosedPTags(html: string): string {
  const pTagRegex = /<p\b[^>]*>/gi;
  let match: RegExpExecArray | null;

  while ((match = pTagRegex.exec(html)) !== null) {
    const pStartIndex = match.index;
    const pTagLength = match[0].length;
    const contentStartIndex = pStartIndex + pTagLength;

    const rest = html.slice(contentStartIndex);
    const nextCloseP = rest.search(/<\/p>/i);
    const nextBlockTag = rest.search(/<p\b|<h[1-6]\b|<\/article>|<\/main>|<\/section>|<\/div>|<\/body>/i);

    if (nextCloseP !== -1 && (nextBlockTag === -1 || nextCloseP < nextBlockTag)) {
      // Properly closed
    } else {
      const insertRelPos = nextBlockTag !== -1 ? nextBlockTag : rest.length;
      const insertAbsPos = contentStartIndex + insertRelPos;
      html = html.slice(0, insertAbsPos) + '</p>' + html.slice(insertAbsPos);
      pTagRegex.lastIndex = insertAbsPos + 4;
    }
  }

  return html;
}

export function extractArticle(
  input: Document | Element | string,
  targetUrl?: string
): ExtractedArticle {
  let doc: Document | null = null;
  let rootElement: Element | null = null;

  if (typeof input === 'string') {
    if (typeof DOMParser !== 'undefined') {
      try {
        doc = new DOMParser().parseFromString(input, 'text/html');
      } catch {}
    }
  } else if ('body' in input && typeof input.querySelectorAll === 'function') {
    doc = input as Document;
  } else if ('querySelectorAll' in input) {
    rootElement = input as Element;
    doc = rootElement.ownerDocument || null;
  }

  if (doc || rootElement) {
    return extractArticleFromDOM(doc, rootElement, targetUrl);
  }

  if (typeof input === 'string') {
    return extractArticleFromString(input, targetUrl);
  }

  return {
    title: 'Untitled Article',
    domain: '',
    url: targetUrl || '',
    timestamp: new Date().toISOString(),
    nodes: [],
    headings: [],
    images: [],
    lists: [],
    tables: [],
    mainText: ''
  };
}

function extractArticleFromDOM(
  doc: Document | null,
  rootElement: Element | null,
  targetUrl?: string
): ExtractedArticle {
  const url = targetUrl || (doc && doc.location ? doc.location.href : '') || '';
  let domain = '';
  try {
    if (url) {
      domain = new URL(url).hostname;
    }
  } catch {}

  // 1. Title Discovery
  let title = 'Untitled Article';
  if (doc) {
    const metaOgTitle = doc.querySelector('meta[property="og:title"]');
    const metaTwTitle = doc.querySelector('meta[name="twitter:title"]');
    const h1El = doc.querySelector('h1');
    if (metaOgTitle && metaOgTitle.getAttribute('content')) {
      title = stripHtmlTags(metaOgTitle.getAttribute('content')!);
    } else if (metaTwTitle && metaTwTitle.getAttribute('content')) {
      title = stripHtmlTags(metaTwTitle.getAttribute('content')!);
    } else if (h1El && h1El.textContent) {
      title = stripHtmlTags(h1El.textContent);
    } else if (doc.title) {
      title = stripHtmlTags(doc.title);
    }
  }

  // 2. Timestamp Discovery
  let timestamp = new Date().toISOString();
  if (doc) {
    const timeEl = doc.querySelector('time[datetime]');
    const metaPub = doc.querySelector('meta[property="article:published_time"], meta[name="dc.date"]');
    if (timeEl && timeEl.getAttribute('datetime')) {
      timestamp = timeEl.getAttribute('datetime')!.trim();
    } else if (metaPub && metaPub.getAttribute('content')) {
      timestamp = metaPub.getAttribute('content')!.trim();
    }
  }

  // 3. Author & Excerpt Discovery
  let author: string | undefined;
  let excerpt: string | undefined;
  if (doc) {
    const metaAuthor = doc.querySelector('meta[name="author"], [rel="author"]');
    if (metaAuthor) {
      author = stripHtmlTags(metaAuthor.getAttribute('content') || metaAuthor.textContent || '');
    }
    const metaDesc = doc.querySelector('meta[name="description"], meta[property="og:description"]');
    if (metaDesc && metaDesc.getAttribute('content')) {
      excerpt = stripHtmlTags(metaDesc.getAttribute('content')!);
    }
  }

  // 4. Content Container Discovery
  let contentContainer: Element | null = null;
  const searchRoot = rootElement || (doc ? doc.body : null);

  if (searchRoot) {
    const articles = searchRoot.querySelectorAll('article');
    if (articles.length > 1) {
      const firstParent = articles[0].parentElement;
      if (firstParent && Array.from(articles).every((a) => a.parentElement === firstParent)) {
        contentContainer = firstParent;
      } else {
        contentContainer = searchRoot;
      }
    } else {
      contentContainer = searchRoot.querySelector(
        'article, main, [role="main"], .post-content, #content, .entry-content, .article-body, .content'
      );
    }
    if (!contentContainer) {
      contentContainer = searchRoot;
    }
  }

  const nodes: ExtractedNode[] = [];
  const headings: ArticleHeading[] = [];
  const images: ArticleImage[] = [];
  const lists: ArticleList[] = [];
  const tables: ArticleTable[] = [];
  const textParts: string[] = [];

  if (contentContainer) {
    const clone = contentContainer.cloneNode(true) as Element;

    for (const selector of NOISE_SELECTORS) {
      clone.querySelectorAll(selector).forEach((el) => el.remove());
    }

    const childElements = clone.querySelectorAll('h1, h2, h3, h4, h5, h6, p, img, ul, ol, table, blockquote, pre');

    childElements.forEach((el) => {
      const tagName = el.tagName.toUpperCase();

      if (/^H[1-6]$/.test(tagName)) {
        const level = parseInt(tagName.substring(1), 10);
        const text = el.textContent ? el.textContent.trim() : '';
        if (text) {
          nodes.push({ type: 'heading', level, text });
          headings.push({ level, text });
          textParts.push(text);
        }
      } else if (tagName === 'P') {
        if (el.closest('blockquote, table, ul, ol')) return;
        const text = el.textContent ? el.textContent.trim() : '';
        if (text) {
          nodes.push({ type: 'paragraph', text });
          textParts.push(text);
        }
      } else if (tagName === 'IMG') {
        const rawSrc = el.getAttribute('src') || (el as any).src || '';
        if (rawSrc) {
          let resolvedSrc = rawSrc;
          if (url) {
            try {
              resolvedSrc = new URL(rawSrc, url).href;
            } catch {}
          }
          const alt = el.getAttribute('alt') || '';
          let caption: string | undefined;
          const figure = el.closest('figure');
          if (figure) {
            const figcaption = figure.querySelector('figcaption');
            if (figcaption && figcaption.textContent) {
              caption = figcaption.textContent.trim();
            }
          }
          nodes.push({ type: 'image', src: resolvedSrc, alt, caption });
          images.push({ src: resolvedSrc, alt, caption });
        }
      } else if (tagName === 'UL' || tagName === 'OL') {
        if (el.closest('ul, ol') && el.parentElement?.tagName.toUpperCase() === 'LI') return;
        const ordered = tagName === 'OL';
        const liEls = el.querySelectorAll('li');
        const items: string[] = [];
        liEls.forEach((li) => {
          const itemText = li.textContent ? li.textContent.trim() : '';
          if (itemText) items.push(itemText);
        });
        if (items.length > 0) {
          nodes.push({ type: 'list', ordered, items });
          lists.push({ ordered, items });
          textParts.push(items.join('\n'));
        }
      } else if (tagName === 'TABLE') {
        const headerEls = el.querySelectorAll('th');
        const headers: string[] = [];
        headerEls.forEach((th) => {
          headers.push(th.textContent ? th.textContent.trim() : '');
        });

        const rowEls = el.querySelectorAll('tr');
        const rows: string[][] = [];
        rowEls.forEach((tr) => {
          const tdEls = tr.querySelectorAll('td');
          if (tdEls.length > 0) {
            const row: string[] = [];
            tdEls.forEach((td) => {
              row.push(td.textContent ? td.textContent.trim() : '');
            });
            rows.push(row);
          }
        });

        if (headers.length > 0 || rows.length > 0) {
          nodes.push({ type: 'table', headers, rows });
          tables.push({ headers, rows });
        }
      } else if (tagName === 'BLOCKQUOTE') {
        const text = el.textContent ? el.textContent.trim() : '';
        if (text) {
          nodes.push({ type: 'blockquote', text });
          textParts.push(text);
        }
      } else if (tagName === 'PRE') {
        const text = el.textContent ? el.textContent : '';
        let language: string | undefined;
        const codeEl = el.querySelector('code');
        if (codeEl) {
          const className = codeEl.getAttribute('class') || '';
          const match = className.match(/language-([a-z0-9_-]+)/i);
          if (match) {
            language = match[1];
          }
        }
        if (text.trim()) {
          nodes.push({ type: 'code', text, language });
          textParts.push(text.trim());
        }
      }
    });

    if (nodes.length === 0) {
      const fallbackText = clone.textContent ? clone.textContent.trim() : '';
      if (fallbackText) {
        nodes.push({ type: 'paragraph', text: fallbackText });
        textParts.push(fallbackText);
      }
    }
  }

  return {
    title,
    domain,
    url,
    timestamp,
    author,
    excerpt,
    nodes,
    headings,
    images,
    lists,
    tables,
    mainText: textParts.join('\n\n')
  };
}

function extractArticleFromString(
  html: string,
  targetUrl?: string
): ExtractedArticle {
  const url = targetUrl || '';
  let domain = '';
  try {
    if (url) domain = new URL(url).hostname;
  } catch {}

  // 1. Metadata via Regex
  const ogTitleMatch = html.match(/<meta[^>]*property=["']og:title["'][^>]*content=["']([^"']+)["']/i) ||
                       html.match(/<meta[^>]*content=["']([^"']+)["'][^>]*property=["']og:title["']/i);
  const twitterTitleMatch = html.match(/<meta[^>]*name=["']twitter:title["'][^>]*content=["']([^"']+)["']/i);
  const h1Match = html.match(/<h1\b[^>]*>([\s\S]*?)<\/h1>/i);
  const titleMatch = html.match(/<title\b[^>]*>([\s\S]*?)<\/title>/i);

  let title = 'Untitled Article';
  if (ogTitleMatch) title = stripHtmlTags(ogTitleMatch[1]);
  else if (twitterTitleMatch) title = stripHtmlTags(twitterTitleMatch[1]);
  else if (h1Match) title = stripHtmlTags(h1Match[1]);
  else if (titleMatch) title = stripHtmlTags(titleMatch[1]);

  const pubTimeMatch = html.match(/<time[^>]*datetime=["']([^"']+)["']/i) ||
                        html.match(/<meta[^>]*property=["']article:published_time["'][^>]*content=["']([^"']+)["']/i);
  let timestamp = new Date().toISOString();
  if (pubTimeMatch) timestamp = stripHtmlTags(pubTimeMatch[1]);

  const authorMatch = html.match(/<meta[^>]*name=["']author["'][^>]*content=["']([^"']+)["']/i);
  const author = authorMatch ? stripHtmlTags(authorMatch[1]) : undefined;

  const descMatch = html.match(/<meta[^>]*name=["']description["'][^>]*content=["']([^"']+)["']/i) ||
                    html.match(/<meta[^>]*property=["']og:description["'][^>]*content=["']([^"']+)["']/i);
  const excerpt = descMatch ? stripHtmlTags(descMatch[1]) : undefined;

  // 2. Strip Noise Sections
  let cleanHtml = html
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '')
    .replace(/<nav\b[^>]*>[\s\S]*?<\/nav>/gi, '')
    .replace(/<footer\b[^>]*>[\s\S]*?<\/footer>/gi, '')
    .replace(/<header\b[^>]*>[\s\S]*?<\/header>/gi, '')
    .replace(/<aside\b[^>]*>[\s\S]*?<\/aside>/gi, '')
    .replace(/<iframe\b[^>]*>[\s\S]*?<\/iframe>/gi, '')
    .replace(/<form\b[^>]*>[\s\S]*?<\/form>/gi, '')
    .replace(/<svg\b[^>]*>[\s\S]*?<\/svg>/gi, '')
    .replace(/<div\b[^>]*class=["'][^"']*(ad-container|comments|sidebar|social-share|related-posts|advertisement)[^"']*["'][\s\S]*?<\/div>/gi, '')
    .replace(/<[^>]*role=["'](complementary|navigation)["'][^>]*>[\s\S]*?<\/[a-z0-9]+>/gi, '');

  // Scrape article/main containers if present
  const articleMatches = [...cleanHtml.matchAll(/<article\b[^>]*>([\s\S]*?)<\/article>/gi)];
  const mainMatch = cleanHtml.match(/<main\b[^>]*>([\s\S]*?)<\/main>/i);

  if (articleMatches.length > 0) {
    cleanHtml = articleMatches.map((m) => m[1]).join('\n');
  } else if (mainMatch) {
    cleanHtml = mainMatch[1];
  }

  cleanHtml = fixUnclosedPTags(cleanHtml);

  const nodes: ExtractedNode[] = [];
  const headings: ArticleHeading[] = [];
  const images: ArticleImage[] = [];
  const lists: ArticleList[] = [];
  const tables: ArticleTable[] = [];
  const textParts: string[] = [];

  // Parse structural elements sequentially
  const tagRegex = /<(h[1-6]|p|figure|img|ul|ol|table|blockquote|pre)\b([^>]*)>([\s\S]*?)<\/\1>|<img\b([^>]*)>/gi;
  let match: RegExpExecArray | null;

  while ((match = tagRegex.exec(cleanHtml)) !== null) {
    const tagName = (match[1] || 'img').toUpperCase();
    const attrs = match[2] || match[4] || '';
    const innerContent = match[3] || '';

    if (/^H[1-6]$/.test(tagName)) {
      const level = parseInt(tagName.substring(1), 10);
      const text = stripHtmlTags(innerContent);
      if (text) {
        nodes.push({ type: 'heading', level, text });
        headings.push({ level, text });
        textParts.push(text);
      }
    } else if (tagName === 'P') {
      const text = stripHtmlTags(innerContent);
      if (text) {
        nodes.push({ type: 'paragraph', text });
        textParts.push(text);
      }
    } else if (tagName === 'IMG' || (tagName === 'FIGURE' && innerContent.includes('<img'))) {
      const srcMatch = (attrs + innerContent).match(/src=["']([^"']+)["']/i);
      const altMatch = (attrs + innerContent).match(/alt=["']([^"']+)["']/i);
      const figcaptionMatch = innerContent.match(/<figcaption\b[^>]*>([\s\S]*?)<\/figcaption>/i);

      if (srcMatch) {
        let src = srcMatch[1];
        if (url) {
          try {
            src = new URL(src, url).href;
          } catch {}
        }
        const alt = altMatch ? altMatch[1] : '';
        const caption = figcaptionMatch ? stripHtmlTags(figcaptionMatch[1]) : undefined;
        nodes.push({ type: 'image', src, alt, caption });
        images.push({ src, alt, caption });
      }
    } else if (tagName === 'UL' || tagName === 'OL') {
      const ordered = tagName === 'OL';
      const liMatches = innerContent.match(/<li\b[^>]*>([\s\S]*?)<\/li>/gi);
      const items: string[] = [];
      if (liMatches) {
        for (const li of liMatches) {
          const itemText = stripHtmlTags(li);
          if (itemText) items.push(itemText);
        }
      }
      if (items.length > 0) {
        nodes.push({ type: 'list', ordered, items });
        lists.push({ ordered, items });
        textParts.push(items.join('\n'));
      }
    } else if (tagName === 'TABLE') {
      const thMatches = innerContent.match(/<th\b[^>]*>([\s\S]*?)<\/th>/gi);
      const headers: string[] = thMatches ? thMatches.map(stripHtmlTags) : [];

      const trMatches = innerContent.match(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi);
      const rows: string[][] = [];
      if (trMatches) {
        for (const tr of trMatches) {
          const tdMatches = tr.match(/<td\b[^>]*>([\s\S]*?)<\/td>/gi);
          if (tdMatches && tdMatches.length > 0) {
            rows.push(tdMatches.map(stripHtmlTags));
          }
        }
      }
      if (headers.length > 0 || rows.length > 0) {
        nodes.push({ type: 'table', headers, rows });
        tables.push({ headers, rows });
      }
    } else if (tagName === 'BLOCKQUOTE') {
      const text = stripHtmlTags(innerContent);
      if (text) {
        nodes.push({ type: 'blockquote', text });
        textParts.push(text);
      }
    } else if (tagName === 'PRE') {
      const text = stripHtmlTags(innerContent);
      const langMatch = innerContent.match(/class=["'][^"']*language-([a-z0-9_-]+)/i);
      const language = langMatch ? langMatch[1] : undefined;
      if (text) {
        nodes.push({ type: 'code', text, language });
        textParts.push(text);
      }
    }
  }

  return {
    title,
    domain,
    url,
    timestamp,
    author,
    excerpt,
    nodes,
    headings,
    images,
    lists,
    tables,
    mainText: textParts.join('\n\n')
  };
}
