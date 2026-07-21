import { MarkerType, type Edge, type Node } from '@xyflow/react';

import type { MapEdge, MapNode } from '@/shared/api/types';

export const MINDMAP_NODE_WIDTH = 240;
export const MINDMAP_NODE_HEIGHT = 156;
export const MINDMAP_OVERVIEW_NODE_ID = '__mindmap_overview__';
export const MINDMAP_OVERVIEW_NODE_WIDTH = 300;
export const MINDMAP_OVERVIEW_NODE_HEIGHT = 120;
const HORIZONTAL_GAP = 72;
const VERTICAL_GAP = 48;

export type MindMapBranchDirection = 'LEFT' | 'RIGHT';

export interface MindMapNodeData extends Record<string, unknown> {
  mapNode: MapNode;
  focused: boolean;
  saving?: boolean;
  branchDirection?: MindMapBranchDirection;
  onSourceJump?: (node: MapNode) => void;
  hasChildren?: boolean;
  collapsed?: boolean;
  onToggleChildren?: (node: MapNode) => void;
}

export type MindMapFlowNode = Node<MindMapNodeData, 'mindMap'>;
export type MindMapFlowEdge = Edge<{ mapEdge: MapEdge }>;

export interface FlowNodeOptions {
  focusNodeId?: string;
  onSourceJump?: (node: MapNode) => void;
}

export interface MindMapPosition {
  x: number;
  y: number;
}

/** 从节点 meta 中读取经过校验的手动坐标。 */
export function getMapNodePosition(mapNode: MapNode): MindMapPosition | undefined {
  const position = mapNode.meta.position;
  if (
    !position ||
    typeof position !== 'object' ||
    !('x' in position) ||
    !('y' in position) ||
    typeof position.x !== 'number' ||
    typeof position.y !== 'number' ||
    !Number.isFinite(position.x) ||
    !Number.isFinite(position.y)
  ) {
    return undefined;
  }

  return { x: position.x, y: position.y };
}

export function isMindMapOverviewNode(node: MindMapFlowNode): boolean {
  return node.id === MINDMAP_OVERVIEW_NODE_ID;
}

/** 创建只用于前端展示的知识库总览节点，不进入接口数据和持久化流程。 */
export function createOverviewFlowNode(
  kbId: string,
  title: string,
  chapterCount: number,
  nodeCount: number,
): MindMapFlowNode {
  return {
    id: MINDMAP_OVERVIEW_NODE_ID,
    type: 'mindMap',
    draggable: false,
    connectable: false,
    position: { x: 0, y: 0 },
    data: {
      mapNode: {
        id: MINDMAP_OVERVIEW_NODE_ID,
        kb_id: kbId,
        version: 1,
        title,
        summary_md: `${chapterCount} 个章节 · ${nodeCount} 个知识节点`,
        node_type: 'overview',
        chunk_refs: [],
        image_refs: [],
        meta: { virtual_root: true },
      },
      focused: false,
    },
  };
}

/** 用虚拟边把总览节点连接到章节节点，仅用于画布展示。 */
export function createOverviewFlowEdges(chapters: MapNode[]): MindMapFlowEdge[] {
  return chapters.map((chapter, index) => {
    const mapEdge: MapEdge = {
      id: `__mindmap_overview_edge__${index}`,
      src: MINDMAP_OVERVIEW_NODE_ID,
      dst: chapter.id,
      relation: 'overview',
    };

    return {
      id: mapEdge.id,
      source: mapEdge.src,
      target: mapEdge.dst,
      type: 'smoothstep',
      selectable: false,
      deletable: false,
      markerEnd: { type: MarkerType.ArrowClosed },
      data: { mapEdge },
    };
  });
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
    position: getMapNodePosition(mapNode) ?? {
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
    interactionWidth: 24,
    markerEnd: { type: MarkerType.ArrowClosed },
    data: { mapEdge },
  }));
}
