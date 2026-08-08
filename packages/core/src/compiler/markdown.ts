import { ExtractedArticle } from './extractor';

export function compileToMarkdown(article: ExtractedArticle): string {
  const frontmatterLines: string[] = [
    '---',
    `title: ${JSON.stringify(article.title)}`,
    `domain: ${JSON.stringify(article.domain)}`,
    `url: ${JSON.stringify(article.url)}`,
    `timestamp: ${JSON.stringify(article.timestamp)}`
  ];

  if (article.author) {
    frontmatterLines.push(`author: ${JSON.stringify(article.author)}`);
  }
  if (article.excerpt) {
    frontmatterLines.push(`excerpt: ${JSON.stringify(article.excerpt)}`);
  }
  frontmatterLines.push('---');
  frontmatterLines.push('');

  const bodyLines: string[] = [];

  // Always include main title as H1 if not already first heading node
  const firstNodeIsH1 = article.nodes.length > 0 && article.nodes[0].type === 'heading' && article.nodes[0].level === 1;
  if (!firstNodeIsH1 && article.title) {
    bodyLines.push(`# ${article.title}`);
    bodyLines.push('');
  }

  for (const node of article.nodes) {
    switch (node.type) {
      case 'heading': {
        const hashes = '#'.repeat(node.level || 1);
        bodyLines.push(`${hashes} ${node.text || ''}`);
        bodyLines.push('');
        break;
      }
      case 'paragraph': {
        if (node.text) {
          bodyLines.push(node.text);
          bodyLines.push('');
        }
        break;
      }
      case 'image': {
        if (node.src) {
          const caption = node.caption ? ` "${node.caption}"` : '';
          bodyLines.push(`![${node.alt || ''}](${node.src}${caption})`);
          bodyLines.push('');
        }
        break;
      }
      case 'list': {
        if (node.items && node.items.length > 0) {
          node.items.forEach((item, idx) => {
            const prefix = node.ordered ? `${idx + 1}.` : '-';
            bodyLines.push(`${prefix} ${item}`);
          });
          bodyLines.push('');
        }
        break;
      }
      case 'table': {
        if (node.headers && node.headers.length > 0) {
          bodyLines.push(`| ${node.headers.join(' | ')} |`);
          bodyLines.push(`| ${node.headers.map(() => '---').join(' | ')} |`);
          if (node.rows) {
            for (const row of node.rows) {
              bodyLines.push(`| ${row.join(' | ')} |`);
            }
          }
          bodyLines.push('');
        } else if (node.rows && node.rows.length > 0) {
          const colCount = node.rows[0].length;
          const dummyHeaders = Array.from({ length: colCount }, (_, i) => `Col ${i + 1}`);
          bodyLines.push(`| ${dummyHeaders.join(' | ')} |`);
          bodyLines.push(`| ${dummyHeaders.map(() => '---').join(' | ')} |`);
          for (const row of node.rows) {
            bodyLines.push(`| ${row.join(' | ')} |`);
          }
          bodyLines.push('');
        }
        break;
      }
      case 'blockquote': {
        if (node.text) {
          const bqLines = node.text.split('\n').map((line) => `> ${line}`);
          bodyLines.push(bqLines.join('\n'));
          bodyLines.push('');
        }
        break;
      }
      case 'code': {
        if (node.text) {
          const lang = node.language || '';
          bodyLines.push('```' + lang);
          bodyLines.push(node.text);
          bodyLines.push('```');
          bodyLines.push('');
        }
        break;
      }
    }
  }

  return frontmatterLines.join('\n') + bodyLines.join('\n').trim() + '\n';
}
