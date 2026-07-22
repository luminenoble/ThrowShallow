import { describe, expect, it } from 'vitest';

import type { MapEdge, MapGraph, MapNode } from '@/shared/api/types';

import {
  addMapChild,
  getGraphDescendants,
  removeMapEdge,
  removeMapNode,
  replaceMapChild,
  replaceMapEdge,
  replaceMapNode,
  replaceParentEdge,
  wouldCreateContainsCycle,
} from './mapGraph';

const parent: MapNode = {
  id: 'parent',
  kb_id: 'kb',
  version: 1,
  title: '父节点',
  summary_md: '',
  node_type: 'chapter',
  chunk_refs: [],
  image_refs: [],
  meta: {},
};

const child: MapNode = { ...parent, id: 'child', title: '子节点', node_type: 'concept' };
const edge: MapEdge = { id: 'edge', src: parent.id, dst: child.id, relation: 'contains' };

describe('mindmap graph cache helpers', () => {
  it('collects descendants across hierarchy and attached-card relations', () => {
    const edges: MapEdge[] = [
      { id: 'a', src: 'chapter', dst: 'concept', relation: 'contains' },
      { id: 'b', src: 'concept', dst: 'example', relation: 'contains' },
      { id: 'c', src: 'chapter', dst: 'related', relation: 'related' },
    ];

    expect(getGraphDescendants(edges, 'chapter')).toEqual(
      new Set(['concept', 'example', 'related']),
    );
  });

  it('stops safely when directed relations contain a cycle', () => {
    const edges: MapEdge[] = [
      { id: 'a', src: 'root', dst: 'child', relation: 'contains' },
      { id: 'b', src: 'child', dst: 'root', relation: 'related' },
    ];

    expect(getGraphDescendants(edges, 'root')).toEqual(new Set(['child']));
  });

  it('replaces an updated node without changing edges', () => {
    const graph: MapGraph = { nodes: [parent], edges: [] };
    const updated = { ...parent, title: '新标题', version: 2 };

    expect(replaceMapNode(graph, updated)).toEqual({ nodes: [updated], edges: [] });
  });

  it('adds and resolves an optimistic child', () => {
    const temporaryNode = { ...child, id: 'temporary-node' };
    const temporaryEdge = { ...edge, id: 'temporary-edge', dst: temporaryNode.id };
    const optimistic = addMapChild({ nodes: [parent], edges: [] }, temporaryNode, temporaryEdge);

    expect(replaceMapChild(optimistic, temporaryNode.id, temporaryEdge.id, child, edge)).toEqual({
      nodes: [parent, child],
      edges: [edge],
    });
  });

  it('removes a node and every connected edge', () => {
    const unrelatedEdge: MapEdge = { id: 'other', src: 'a', dst: 'b', relation: 'related' };
    const graph: MapGraph = { nodes: [parent, child], edges: [edge, unrelatedEdge] };

    expect(removeMapNode(graph, child.id)).toEqual({
      nodes: [parent],
      edges: [unrelatedEdge],
    });
  });

  it('replaces a child parent edge while preserving unrelated relations', () => {
    const related: MapEdge = { id: 'related', src: 'a', dst: child.id, relation: 'related' };
    const nextParentEdge: MapEdge = {
      id: 'temporary',
      src: 'next-parent',
      dst: child.id,
      relation: 'contains',
    };
    const graph = replaceParentEdge(
      { nodes: [parent, child], edges: [edge, related] },
      child.id,
      nextParentEdge,
    );

    expect(graph.edges).toEqual([related, nextParentEdge]);
    expect(replaceMapEdge(graph, nextParentEdge.id, edge)?.edges).toEqual([related, edge]);
    expect(removeMapEdge(graph, related.id).edges).toEqual([nextParentEdge]);
  });

  it('rejects self links and links from a descendant to its ancestor', () => {
    const nested: MapEdge = {
      id: 'nested',
      src: child.id,
      dst: 'grandchild',
      relation: 'contains',
    };

    expect(wouldCreateContainsCycle([edge, nested], child.id, child.id)).toBe(true);
    expect(wouldCreateContainsCycle([edge, nested], 'grandchild', parent.id)).toBe(true);
    expect(wouldCreateContainsCycle([edge, nested], parent.id, 'grandchild')).toBe(false);
  });
});
