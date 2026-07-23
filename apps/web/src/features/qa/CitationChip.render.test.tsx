import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { CitationText } from './CitationChip';

describe('回答 Markdown 安全渲染', () => {
  it('支持 GFM 格式并丢弃危险原始 HTML', () => {
    const html = renderToStaticMarkup(
      <CitationText
        content={'**安全回答**\n\n- 要点\n\n<img src=x onerror="alert(1)"><script>alert(2)</script>'}
        citations={[]}
      />,
    );
    expect(html).toContain('<strong>安全回答</strong>');
    expect(html).toContain('<li>要点</li>');
    expect(html).not.toContain('<script');
    expect(html).not.toContain('<img');
    expect(html).not.toContain('onerror');
  });
});
