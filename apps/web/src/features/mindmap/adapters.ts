import { MarkerType, type Edge, type Node } from '@xyflow/react';

import type { MapEdge, MapNode } from '@/shared/api/types';

export const MINDMAP_NODE_WIDTH = 240;
export const MINDMAP_NODE_HEIGHT = 156;
const HORIZONTAL_GAP = 72;
const VERTICAL_GAP = 48;

export interface MindMapNodeData extends Record<string, unknown> {
  mapNode: MapNode;
  focused: boolean;
  onSourceJump?: (node: MapNode) => void;
}

export type MindMapFlowNode = Node<MindMapNodeData, 'mindMap'>;
export type MindMapFlowEdge = Edge<{ mapEdge: MapEdge }>;

export interface FlowNodeOptions {
  focusNodeId?: string;
  onSourceJump?: (node: MapNode) => void;
}

/**
 * 将接口节点转换为 React Flow 节点。
 * 确定性网格坐标既用于 ELK 运行前的即时渲染，也用于布局失败时回退。
 */
export function toFlowNodes(nodes: MapNode[], options: FlowNodeOptions = {}): MindMapFlowNode[] {
  const columns = Math.max(1, Math.ceil(Math.sqrt(nodes.length * 1.6)));

  return nodes.map((mapNode, index) => ({
    id: mapNode.id,
    type: 'mindMap',
    position: {
      x: (index % columns) * (MINDMAP_NODE_WIDTH + HORIZONTAL_GAP),
      y: Math.floor(index / columns) * (MINDMAP_NODE_HEIGHT + VERTICAL_GAP),
    },
    data: {
      mapNode,
      focused: mapNode.id === options.focusNodeId,
      onSourceJump: options.onSourceJump,
    },
  }));
}

/** 将接口边的 src/dst 字段适配为 React Flow 的 source/target。 */
export function toFlowEdges(edges: MapEdge[]): MindMapFlowEdge[] {
  return edges.map((mapEdge) => ({
    id: mapEdge.id,
    source: mapEdge.src,
    target: mapEdge.dst,
    type: 'smoothstep',
    markerEnd: { type: MarkerType.ArrowClosed },
    data: { mapEdge },
  }));
}
