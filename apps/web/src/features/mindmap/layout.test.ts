import { describe, expect, it } from 'vitest';

import type { MapEdge, MapNode } from '@/shared/api/types';

import {
  MINDMAP_OVERVIEW_NODE_ID,
  createOverviewFlowEdges,
  createOverviewFlowNode,
  toFlowEdges,
  toFlowNodes,
} from './adapters';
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

  it('packs independent subgraphs into separate regions', async () => {
    const nodes = toFlowNodes([
      mapNode('chapter-a'),
      mapNode('concept-a'),
      mapNode('chapter-b'),
      mapNode('concept-b'),
    ]);
    const edges = toFlowEdges([
      mapEdge('edge-a', 'chapter-a', 'concept-a'),
      mapEdge('edge-b', 'chapter-b', 'concept-b'),
    ]);

    const result = await layoutMindMap(nodes, edges);
    const byId = new Map(result.map((node) => [node.id, node]));

    expect(byId.get('chapter-a')!.position.x).not.toBeCloseTo(byId.get('chapter-b')!.position.x);
    expect(byId.get('chapter-a')!.position.x).toBeLessThan(byId.get('concept-a')!.position.x);
    expect(byId.get('chapter-b')!.position.x).toBeLessThan(byId.get('concept-b')!.position.x);
  });

  it('places independent chapters on both sides of the overview node', async () => {
    const sourceNodes = [
      mapNode('chapter-a'),
      mapNode('concept-a'),
      mapNode('chapter-b'),
      mapNode('concept-b'),
    ];
    const nodes = [createOverviewFlowNode('kb-1', '知识库总览', 2, 4), ...toFlowNodes(sourceNodes)];
    const edges = [
      ...createOverviewFlowEdges([sourceNodes[0], sourceNodes[2]]),
      ...toFlowEdges([
        mapEdge('edge-a', 'chapter-a', 'concept-a'),
        mapEdge('edge-b', 'chapter-b', 'concept-b'),
      ]),
    ];

    const result = await layoutMindMap(nodes, edges);
    const byId = new Map(result.map((node) => [node.id, node]));
    const overviewX = byId.get(MINDMAP_OVERVIEW_NODE_ID)!.position.x;

    expect(byId.get('chapter-a')!.position.x).toBeLessThan(overviewX);
    expect(byId.get('chapter-b')!.position.x).toBeGreaterThan(overviewX);
    expect(byId.get('chapter-a')!.data.branchDirection).toBe('LEFT');
    expect(byId.get('chapter-b')!.data.branchDirection).toBe('RIGHT');
  });

  it('preserves a valid position saved in node meta', async () => {
    const pinnedNode = mapNode('pinned');
    pinnedNode.meta.position = { x: 880, y: 420 };
    const nodes = toFlowNodes([pinnedNode, mapNode('child')]);
    const edges = toFlowEdges([mapEdge('edge', 'pinned', 'child')]);

    const result = await layoutMindMap(nodes, edges);
    const pinnedResult = result.find((node) => node.id === 'pinned');

    expect(pinnedResult?.position).toEqual({ x: 880, y: 420 });
  });
});
