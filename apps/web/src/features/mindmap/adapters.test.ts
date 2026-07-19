import { MarkerType } from '@xyflow/react';
import { describe, expect, it, vi } from 'vitest';

import type { MapEdge, MapNode } from '@/shared/api/types';

import {
  createOverviewFlowEdges,
  createOverviewFlowNode,
  toFlowEdges,
  toFlowNodes,
} from './adapters';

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

describe('mindmap adapters', () => {
  it('将 MapNode 转换为带焦点状态的 React Flow 节点', () => {
    const sourceJump = vi.fn();
    const nodes = [mapNode('node-1'), mapNode('node-2')];

    const result = toFlowNodes(nodes, { focusNodeId: 'node-2', onSourceJump: sourceJump });

    expect(result).toHaveLength(2);
    expect(result[0]).toMatchObject({ id: 'node-1', type: 'mindMap', data: { focused: false } });
    expect(result[1]).toMatchObject({ id: 'node-2', type: 'mindMap', data: { focused: true } });
    expect(result[0].position).not.toEqual(result[1].position);
    expect(result[1].data.mapNode).toBe(nodes[1]);
    expect(result[1].data.onSourceJump).toBe(sourceJump);
  });

  it('将 MapEdge 的端点字段转换为 React Flow 边', () => {
    const edge: MapEdge = {
      id: 'edge-1',
      src: 'node-1',
      dst: 'node-2',
      relation: 'contains',
    };

    const [result] = toFlowEdges([edge]);

    expect(result).toMatchObject({
      id: 'edge-1',
      source: 'node-1',
      target: 'node-2',
      type: 'smoothstep',
      markerEnd: { type: MarkerType.ArrowClosed },
      data: { mapEdge: edge },
    });
  });

  it('优先使用 meta.position 中的有效手动坐标', () => {
    const node = mapNode('pinned-node');
    node.meta.position = { x: 720, y: 360 };

    const [result] = toFlowNodes([node]);

    expect(result.position).toEqual({ x: 720, y: 360 });
  });

  it('总览节点和虚拟边不可参与手动连线或删除', () => {
    const chapter = { ...mapNode('chapter'), node_type: 'chapter' };
    const overview = createOverviewFlowNode('kb-1', '操作系统', 1, 2);
    const [overviewEdge] = createOverviewFlowEdges([chapter]);

    expect(overview.connectable).toBe(false);
    expect(overviewEdge.selectable).toBe(false);
    expect(overviewEdge.deletable).toBe(false);
  });
});
