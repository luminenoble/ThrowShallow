import { describe, expect, it } from 'vitest';

import type { MapEdge, MapNode } from '@/shared/api/types';

import { toFlowEdges, toFlowNodes } from './adapters';
import { layoutMindMap } from './layout';

function mapNode(id: string): MapNode {
  return {
    id,
    kb_id: 'kb-1',
    version: 1,
    title: `节点 ${id}`,
    summary_md: '摘要',
    node_type: 'concept',
    chunk_refs: [],
    image_refs: [],
    meta: {},
  };
}

function mapEdge(id: string, src: string, dst: string): MapEdge {
  return { id, src, dst, relation: 'contains' };
}

describe('layoutMindMap', () => {
  it('按父子边从左向右排列节点并保留节点数据', async () => {
    const sourceNodes = [mapNode('chapter'), mapNode('concept'), mapNode('example')];
    const nodes = toFlowNodes(sourceNodes);
    const edges = toFlowEdges([
      mapEdge('edge-1', 'chapter', 'concept'),
      mapEdge('edge-2', 'concept', 'example'),
    ]);

    const result = await layoutMindMap(nodes, edges);
    const byId = new Map(result.map((node) => [node.id, node]));

    expect(result).toHaveLength(nodes.length);
    expect(byId.get('chapter')!.position.x).toBeLessThan(byId.get('concept')!.position.x);
    expect(byId.get('concept')!.position.x).toBeLessThan(byId.get('example')!.position.x);
    expect(byId.get('concept')!.data.mapNode).toBe(sourceNodes[1]);
  });

  it('空图直接返回且异常边不会导致布局失败', async () => {
    await expect(layoutMindMap([], [])).resolves.toEqual([]);

    const nodes = toFlowNodes([mapNode('chapter')]);
    const edges = toFlowEdges([mapEdge('dangling', 'chapter', 'missing')]);
    const result = await layoutMindMap(nodes, edges);

    expect(result).toHaveLength(1);
    expect(Number.isFinite(result[0].position.x)).toBe(true);
    expect(Number.isFinite(result[0].position.y)).toBe(true);
  });
});
