import type { ELK as ElkInstance, ElkNode } from 'elkjs';

import {
  MINDMAP_NODE_HEIGHT,
  MINDMAP_NODE_WIDTH,
  MINDMAP_OVERVIEW_NODE_HEIGHT,
  MINDMAP_OVERVIEW_NODE_ID,
  MINDMAP_OVERVIEW_NODE_WIDTH,
  getMapNodePosition,
  isMindMapOverviewNode,
  type MindMapBranchDirection,
  type MindMapFlowEdge,
  type MindMapFlowNode,
} from './adapters';

export type LayoutDirection = 'RIGHT' | 'DOWN' | 'LEFT' | 'UP';

export interface MindMapLayoutOptions {
  direction?: LayoutDirection;
}

let elkPromise: Promise<ElkInstance> | undefined;
const COMPONENT_GAP_X = 120;
const COMPONENT_GAP_Y = 96;
const CANVAS_PADDING = 24;
const OVERVIEW_BRANCH_GAP = 144;

interface MindMapComponent {
  nodes: MindMapFlowNode[];
  edges: MindMapFlowEdge[];
}

interface PositionedComponent {
  positions: Map<string, { x: number; y: number }>;
  width: number;
  height: number;
}

interface PackedOverview {
  positions: Map<string, { x: number; y: number }>;
  branchDirections: Map<string, MindMapBranchDirection>;
}

/** 延迟加载 ELK，避免把体积较大的布局引擎放进首屏主包。 */
async function getElk(): Promise<ElkInstance> {
  elkPromise ??= import('elkjs/lib/elk.bundled.js').then(({ default: ELK }) => new ELK());
  return elkPromise;
}

function collectComponents(nodes: MindMapFlowNode[], edges: MindMapFlowEdge[]): MindMapComponent[] {
  const nodesById = new Map(nodes.map((node) => [node.id, node]));
  const neighbors = new Map(nodes.map((node) => [node.id, new Set<string>()]));

  edges.forEach((edge) => {
    neighbors.get(edge.source)?.add(edge.target);
    neighbors.get(edge.target)?.add(edge.source);
  });

  const visited = new Set<string>();
  const components: MindMapComponent[] = [];

  nodes.forEach((startNode) => {
    if (visited.has(startNode.id)) return;

    const queue = [startNode.id];
    const componentIds = new Set<string>();
    visited.add(startNode.id);

    for (let index = 0; index < queue.length; index += 1) {
      const nodeId = queue[index];
      componentIds.add(nodeId);
      neighbors.get(nodeId)?.forEach((neighborId) => {
        if (visited.has(neighborId)) return;
        visited.add(neighborId);
        queue.push(neighborId);
      });
    }

    components.push({
      nodes: [...componentIds].map((nodeId) => nodesById.get(nodeId)!),
      edges: edges.filter((edge) => componentIds.has(edge.source) && componentIds.has(edge.target)),
    });
  });

  return components;
}

async function layoutComponent(
  elk: ElkInstance,
  component: MindMapComponent,
  componentIndex: number,
  direction: LayoutDirection,
): Promise<PositionedComponent> {
  const graph: ElkNode = {
    id: `mindmap-component-${componentIndex}`,
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': direction,
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.spacing.nodeNode': '40',
      'elk.layered.spacing.nodeNodeBetweenLayers': '80',
      'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
      'elk.padding': '[top=0,left=0,bottom=0,right=0]',
    },
    children: component.nodes.map((node) => ({
      id: node.id,
      width: MINDMAP_NODE_WIDTH,
      height: MINDMAP_NODE_HEIGHT,
    })),
    edges: component.edges.map((edge) => ({
      id: edge.id,
      sources: [edge.source],
      targets: [edge.target],
    })),
  };

  const result = await elk.layout(graph);
  const children = result.children ?? [];
  const minX = Math.min(...children.map((node) => node.x ?? 0));
  const minY = Math.min(...children.map((node) => node.y ?? 0));
  const positions = new Map(
    children.map((node) => [node.id, { x: (node.x ?? 0) - minX, y: (node.y ?? 0) - minY }]),
  );
  const width = Math.max(
    ...children.map((node) => (node.x ?? 0) - minX + (node.width ?? MINDMAP_NODE_WIDTH)),
  );
  const height = Math.max(
    ...children.map((node) => (node.y ?? 0) - minY + (node.height ?? MINDMAP_NODE_HEIGHT)),
  );

  return { positions, width, height };
}

function packGridComponents(
  components: PositionedComponent[],
): Map<string, { x: number; y: number }> {
  const columnCount = Math.max(1, Math.ceil(Math.sqrt(components.length)));
  const columnHeights = Array<number>(columnCount).fill(0);
  const columnWidths = Array<number>(columnCount).fill(0);
  const assignments = components.map((component) => {
    let column = 0;
    for (let index = 1; index < columnCount; index += 1) {
      if (columnHeights[index] < columnHeights[column]) column = index;
    }

    const y = columnHeights[column];
    columnHeights[column] += component.height + COMPONENT_GAP_Y;
    columnWidths[column] = Math.max(columnWidths[column], component.width);
    return { component, column, y };
  });
  const columnX = columnWidths.map((_, index) =>
    columnWidths.slice(0, index).reduce((sum, width) => sum + width + COMPONENT_GAP_X, 0),
  );
  const positions = new Map<string, { x: number; y: number }>();

  assignments.forEach(({ component, column, y }) => {
    component.positions.forEach((position, nodeId) => {
      positions.set(nodeId, {
        x: position.x + columnX[column] + CANVAS_PADDING,
        y: position.y + y + CANVAS_PADDING,
      });
    });
  });

  return positions;
}

function totalSideHeight(components: PositionedComponent[]): number {
  return components.reduce(
    (sum, component, index) => sum + component.height + (index > 0 ? COMPONENT_GAP_Y : 0),
    0,
  );
}

function packOverviewComponents(
  components: PositionedComponent[],
  directions: MindMapBranchDirection[],
): PackedOverview {
  const entries = components.map((component, index) => ({
    component,
    direction: directions[index],
  }));
  const leftEntries = entries.filter(({ direction }) => direction === 'LEFT');
  const rightEntries = entries.filter(({ direction }) => direction === 'RIGHT');
  const leftHeight = totalSideHeight(leftEntries.map(({ component }) => component));
  const rightHeight = totalSideHeight(rightEntries.map(({ component }) => component));
  const layoutHeight = Math.max(leftHeight, rightHeight, MINDMAP_OVERVIEW_NODE_HEIGHT);
  const maxLeftWidth = Math.max(0, ...leftEntries.map(({ component }) => component.width));
  const overviewX = CANVAS_PADDING + maxLeftWidth + OVERVIEW_BRANCH_GAP;
  const overviewY = CANVAS_PADDING + (layoutHeight - MINDMAP_OVERVIEW_NODE_HEIGHT) / 2;
  const rightX = overviewX + MINDMAP_OVERVIEW_NODE_WIDTH + OVERVIEW_BRANCH_GAP;
  const positions = new Map<string, { x: number; y: number }>([
    [MINDMAP_OVERVIEW_NODE_ID, { x: overviewX, y: overviewY }],
  ]);
  const branchDirections = new Map<string, MindMapBranchDirection>();

  const placeSide = (
    sideEntries: typeof entries,
    direction: MindMapBranchDirection,
    sideHeight: number,
  ) => {
    let y = CANVAS_PADDING + (layoutHeight - sideHeight) / 2;

    sideEntries.forEach(({ component }) => {
      const x = direction === 'LEFT' ? overviewX - OVERVIEW_BRANCH_GAP - component.width : rightX;

      component.positions.forEach((position, nodeId) => {
        positions.set(nodeId, { x: position.x + x, y: position.y + y });
        branchDirections.set(nodeId, direction);
      });
      y += component.height + COMPONENT_GAP_Y;
    });
  };

  placeSide(leftEntries, 'LEFT', leftHeight);
  placeSide(rightEntries, 'RIGHT', rightHeight);

  return { positions, branchDirections };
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

  const overviewNode = nodes.find(isMindMapOverviewNode);
  const contentNodes = nodes.filter((node) => !isMindMapOverviewNode(node));
  if (contentNodes.length === 0) {
    return nodes.map((node) => ({ ...node, position: { x: CANVAS_PADDING, y: CANVAS_PADDING } }));
  }

  const nodeIds = new Set(contentNodes.map((node) => node.id));
  const validEdges = edges.filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target));
  const components = collectComponents(contentNodes, validEdges);
  const directions: MindMapBranchDirection[] = components.map((_, index) => {
    if (!overviewNode) return options.direction === 'LEFT' ? 'LEFT' : 'RIGHT';
    if (components.length === 1) return 'RIGHT';
    return index % 2 === 0 ? 'LEFT' : 'RIGHT';
  });
  const elk = await getElk();
  const positionedComponents = await Promise.all(
    components.map((component, index) =>
      layoutComponent(
        elk,
        component,
        index,
        overviewNode ? directions[index] : (options.direction ?? 'RIGHT'),
      ),
    ),
  );
  const packedOverview = overviewNode
    ? packOverviewComponents(positionedComponents, directions)
    : undefined;
  const positions = packedOverview?.positions ?? packGridComponents(positionedComponents);

  return nodes.map((node) => ({
    ...node,
    position: getMapNodePosition(node.data.mapNode) ?? positions.get(node.id) ?? node.position,
    data: {
      ...node.data,
      branchDirection: packedOverview?.branchDirections.get(node.id),
    },
  }));
}
