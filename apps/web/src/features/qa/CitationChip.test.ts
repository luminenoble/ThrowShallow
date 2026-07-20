import { describe, expect, it } from 'vitest';

import type { Citation } from '@/shared/api/types';

import { parseCitationSegments } from './citationSegments';

const NODE_A = '0de00000-0000-4000-8000-000000000010';
const NODE_B = '0de00000-0000-4000-8000-000000000005';
const citations: Citation[] = [
  { node_id: NODE_A, anchors: [{ doc_id: 'doc-1', page_no: 6 }] },
  { node_id: NODE_B, anchors: [{ doc_id: 'doc-1', page_no: 1 }] },
];

describe('parseCitationSegments', () => {
  it('将节点标记拆为可交互引用并保留正文', () => {
    const segments = parseCitationSegments(
      `定义 [node:${NODE_A}]，开销 [node:${NODE_B}]。`,
      citations,
    );

    expect(segments.filter((segment) => segment.type === 'citation')).toMatchObject([
      { index: 1, citation: { node_id: NODE_A } },
      { index: 2, citation: { node_id: NODE_B } },
    ]);
    expect(
      segments
        .filter((segment) => segment.type === 'text')
        .map((segment) => segment.value)
        .join(''),
    ).toBe('定义 ，开销 。');
  });

  it('重复节点沿用同一个引用序号', () => {
    const segments = parseCitationSegments(`[node:${NODE_A}] 再次 [node:${NODE_A}]`, citations);
    const indexes = segments
      .filter((segment) => segment.type === 'citation')
      .map((segment) => segment.index);

    expect(indexes).toEqual([1, 1]);
  });

  it('流式传输中的不完整标记暂时按文本显示', () => {
    expect(parseCitationSegments('回答 [node:0de00000-', []).at(-1)).toMatchObject({
      type: 'text',
      value: '回答 [node:0de00000-',
    });
  });
});
