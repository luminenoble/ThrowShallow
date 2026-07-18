import { MarkerType, type Edge, type Node } from '@xyflow/react';

import type { MapEdge, MapNode } from '@/shared/api/types';

const NODE_WIDTH = 240;
const NODE_HEIGHT = 132;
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
 * 首版使用确定性网格坐标，后续由 layout.ts 的 ELK 结果替换 position。
 */
export function toFlowNodes(nodes: MapNode[], options: FlowNodeOptions = {}): MindMapFlowNode[] {
  const columns = Math.max(1, Math.ceil(Math.sqrt(nodes.length * 1.6)));

  return nodes.map((mapNode, index) => ({
    id: mapNode.id,
    type: 'mindMap',
    position: {
      x: (index % columns) * (NODE_WIDTH + HORIZONTAL_GAP),
      y: Math.floor(index / columns) * (NODE_HEIGHT + VERTICAL_GAP),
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
