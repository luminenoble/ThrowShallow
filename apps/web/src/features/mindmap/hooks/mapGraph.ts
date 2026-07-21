import type { MapEdge, MapGraph, MapNode } from '@/shared/api/types';

/** 用服务端节点替换缓存中的同 id 节点。 */
export function replaceMapNode(graph: MapGraph | undefined, node: MapNode): MapGraph | undefined {
  if (!graph) return graph;
  return {
    ...graph,
    nodes: graph.nodes.map((item) => (item.id === node.id ? node : item)),
  };
}

/** 乐观加入一个子节点及其父子边。 */
export function addMapChild(graph: MapGraph, node: MapNode, edge: MapEdge): MapGraph {
  return {
    nodes: [...graph.nodes, node],
    edges: [...graph.edges, edge],
  };
}

/** 创建成功后，用服务端对象替换临时节点和边。 */
export function replaceMapChild(
  graph: MapGraph | undefined,
  temporaryNodeId: string,
  temporaryEdgeId: string,
  node: MapNode,
  edge: MapEdge,
): MapGraph | undefined {
  if (!graph) return graph;
  return {
    nodes: graph.nodes.map((item) => (item.id === temporaryNodeId ? node : item)),
    edges: graph.edges.map((item) => (item.id === temporaryEdgeId ? edge : item)),
  };
}

/** 乐观删除节点以及所有与它相连的边。 */
export function removeMapNode(graph: MapGraph, nodeId: string): MapGraph {
  return {
    nodes: graph.nodes.filter((node) => node.id !== nodeId),
    edges: graph.edges.filter((edge) => edge.src !== nodeId && edge.dst !== nodeId),
  };
}

/** 将子节点原有的 contains 父边替换为新边。 */
export function replaceParentEdge(graph: MapGraph, childId: string, edge: MapEdge): MapGraph {
  return {
    ...graph,
    edges: [
      ...graph.edges.filter((item) => item.relation !== 'contains' || item.dst !== childId),
      edge,
    ],
  };
}

/** 用服务端边替换缓存中的临时边。 */
export function replaceMapEdge(
  graph: MapGraph | undefined,
  temporaryEdgeId: string,
  edge: MapEdge,
): MapGraph | undefined {
  if (!graph) return graph;
  return {
    ...graph,
    edges: graph.edges.map((item) => (item.id === temporaryEdgeId ? edge : item)),
  };
}

/** 从缓存图中删除一条边。 */
export function removeMapEdge(graph: MapGraph, edgeId: string): MapGraph {
  return {
    ...graph,
    edges: graph.edges.filter((edge) => edge.id !== edgeId),
  };
}

/**
 * 返回节点沿有向边覆盖的全部下挂节点。
 *
 * 例题、往年题和 QA 沉淀常通过 related/derived_from 挂到知识点；折叠时也应随
 * 上游知识点隐藏。visited 集合确保网状关系或异常环路不会导致无限遍历。
 */
export function getGraphDescendants(edges: MapEdge[], rootId: string): Set<string> {
  const childrenByParent = new Map<string, string[]>();
  edges.forEach((edge) => {
    const children = childrenByParent.get(edge.src) ?? [];
    children.push(edge.dst);
    childrenByParent.set(edge.src, children);
  });

  const descendants = new Set<string>();
  const visited = new Set<string>([rootId]);
  const pending = [...(childrenByParent.get(rootId) ?? [])];
  while (pending.length > 0) {
    const current = pending.pop()!;
    if (visited.has(current)) continue;
    visited.add(current);
    descendants.add(current);
    pending.push(...(childrenByParent.get(current) ?? []));
  }
  return descendants;
}

/** 判断添加 parent → child 的 contains 边是否会形成环。 */
export function wouldCreateContainsCycle(
  edges: MapEdge[],
  parentId: string,
  childId: string,
): boolean {
  if (parentId === childId) return true;

  const childrenByParent = new Map<string, string[]>();
  edges.forEach((edge) => {
    if (edge.relation !== 'contains') return;
    const children = childrenByParent.get(edge.src) ?? [];
    children.push(edge.dst);
    childrenByParent.set(edge.src, children);
  });

  const pending = [childId];
  const visited = new Set<string>();
  while (pending.length > 0) {
    const current = pending.pop()!;
    if (current === parentId) return true;
    if (visited.has(current)) continue;
    visited.add(current);
    pending.push(...(childrenByParent.get(current) ?? []));
  }
  return false;
}
