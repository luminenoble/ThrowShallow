import type { ELK as ElkInstance, ElkNode } from 'elkjs';

import {
  MINDMAP_NODE_HEIGHT,
  MINDMAP_NODE_WIDTH,
  type MindMapFlowEdge,
  type MindMapFlowNode,
} from './adapters';

export type LayoutDirection = 'RIGHT' | 'DOWN' | 'LEFT' | 'UP';

export interface MindMapLayoutOptions {
  direction?: LayoutDirection;
}

let elkPromise: Promise<ElkInstance> | undefined;

/** 延迟加载 ELK，避免把体积较大的布局引擎放进首屏主包。 */
async function getElk(): Promise<ElkInstance> {
  elkPromise ??= import('elkjs/lib/elk.bundled.js').then(({ default: ELK }) => new ELK());
  return elkPromise;
}

/**
 * 使用 ELK layered 算法计算节点坐标，不修改节点数据和边。
 * 孤立节点也会参与布局；指向不存在节点的异常边会被忽略。
 */
export async function layoutMindMap(
  nodes: MindMapFlowNode[],
  edges: MindMapFlowEdge[],
  options: MindMapLayoutOptions = {},
): Promise<MindMapFlowNode[]> {
  if (nodes.length === 0) return nodes;

  const nodeIds = new Set(nodes.map((node) => node.id));
  const graph: ElkNode = {
    id: 'mindmap-root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': options.direction ?? 'RIGHT',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.spacing.nodeNode': '48',
      'elk.layered.spacing.nodeNodeBetweenLayers': '96',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.padding': '[top=32,left=32,bottom=32,right=32]',
    },
    children: nodes.map((node) => ({
      id: node.id,
      width: MINDMAP_NODE_WIDTH,
      height: MINDMAP_NODE_HEIGHT,
    })),
    edges: edges
      .filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target))
      .map((edge) => ({
        id: edge.id,
        sources: [edge.source],
        targets: [edge.target],
      })),
  };

  const elk = await getElk();
  const result = await elk.layout(graph);
  const positions = new Map(
    (result.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]),
  );

  return nodes.map((node) => ({
    ...node,
    position: positions.get(node.id) ?? node.position,
  }));
}
