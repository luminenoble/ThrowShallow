import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { App as AntdApp } from 'antd';

import { ApiError } from '@/shared/api/client';
import type { MapEdge, MapGraph, MapNode } from '@/shared/api/types';
import { useApiClient } from '@/shared/hooks';

import type { MindMapPosition } from '../adapters';
import {
  addMapChild,
  removeMapEdge,
  removeMapNode,
  replaceMapChild,
  replaceMapEdge,
  replaceMapNode,
  replaceParentEdge,
} from './mapGraph';

export interface MapNodeDraft {
  title: string;
  summary_md: string;
  node_type: string;
}

interface SaveNodePositionInput {
  node: MapNode;
  position?: MindMapPosition;
}

interface CreateChildNodeInput {
  parent: MapNode;
  draft: MapNodeDraft;
}

interface UpdateNodeInput {
  node: MapNode;
  draft: MapNodeDraft;
}

interface DeleteNodeInput {
  node: MapNode;
}

interface ConnectNodesInput {
  parentId: string;
  childId: string;
  previousParentEdge?: MapEdge;
}

interface DeleteEdgeInput {
  edge: MapEdge;
}

interface MergeNodesInput {
  target: MapNode;
  source: MapNode;
}

interface MergeNodesResult {
  node: MapNode;
  removed_node_id: string;
  edges: MapEdge[];
}

interface GraphMutationContext {
  previousGraph?: MapGraph;
}

interface CreateChildNodeContext extends GraphMutationContext {
  temporaryNodeId: string;
  temporaryEdgeId: string;
}

interface EdgeMutationContext extends GraphMutationContext {
  temporaryEdgeId: string;
}

interface CreateChildNodeResult {
  node: MapNode;
  edge: MapEdge;
}

let optimisticSequence = 0;

function optimisticId(kind: 'node' | 'edge'): string {
  optimisticSequence += 1;
  return `optimistic-${kind}-${Date.now()}-${optimisticSequence}`;
}

function errorDescription(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function metaWithPosition(
  meta: Record<string, unknown>,
  position: MindMapPosition | undefined,
): Record<string, unknown> {
  const next = { ...meta };
  if (position) next.position = position;
  else delete next.position;
  return next;
}

/** MAP 数据入口：整图查询与节点 CRUD/位置的乐观更新。 */
export function useMapData(kbId: string) {
  const client = useApiClient();
  const queryClient = useQueryClient();
  const { modal, notification } = AntdApp.useApp();
  const queryKey = ['map', kbId] as const;
  const graphQuery = useQuery({
    queryKey,
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });

  const restoreConflict = (
    error: unknown,
    context: GraphMutationContext | undefined,
    title: string,
    content: string,
  ): boolean => {
    if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
    if (!(error instanceof ApiError) || error.status !== 409) return false;

    const detail = error.detail as { node?: MapNode } | undefined;
    if (detail?.node) {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceMapNode(graph, detail.node!));
    }
    modal.warning({ title, content, okText: '知道了' });
    return true;
  };

  const positionMutation = useMutation<
    MapNode,
    unknown,
    SaveNodePositionInput,
    GraphMutationContext
  >({
    mutationFn: ({ node, position }) =>
      client.request<MapNode>(`/map/nodes/${node.id}`, {
        method: 'PATCH',
        body: {
          version: node.version,
          meta: metaWithPosition(node.meta, position),
        },
      }),
    onMutate: async ({ node, position }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      const optimisticNode: MapNode = {
        ...node,
        meta: metaWithPosition(node.meta, position),
      };
      queryClient.setQueryData<MapGraph>(queryKey, (graph) =>
        replaceMapNode(graph, optimisticNode),
      );
      return { previousGraph };
    },
    onSuccess: (updatedNode) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceMapNode(graph, updatedNode));
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (
        restoreConflict(
          error,
          context,
          '节点位置保存冲突',
          '该节点已被其他成员修改，画布已恢复服务器中的最新版本，请重新拖动。',
        )
      ) {
        return;
      }
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '节点位置保存失败',
        description: errorDescription(error, '画布已恢复到拖动前的位置'),
      });
    },
  });

  const createChildMutation = useMutation<
    CreateChildNodeResult,
    unknown,
    CreateChildNodeInput,
    CreateChildNodeContext
  >({
    mutationFn: async ({ parent, draft }) => {
      let createdNode: MapNode | undefined;
      try {
        createdNode = await client.request<MapNode>('/map/nodes', {
          method: 'POST',
          body: {
            kb_id: kbId,
            ...draft,
            chunk_refs: [],
            image_refs: [],
            meta: { created_by: 'user', qa_thread_id: null },
          },
        });
        const edge = await client.request<MapEdge>('/map/edges', {
          method: 'POST',
          body: {
            kb_id: kbId,
            src: parent.id,
            dst: createdNode.id,
            relation: 'contains',
          },
        });
        return { node: createdNode, edge };
      } catch (error) {
        if (createdNode) {
          try {
            await client.request<void>(`/map/nodes/${createdNode.id}`, { method: 'DELETE' });
          } catch {
            /* 创建边失败时尽力清理孤立节点，清理失败交由下次刷新处理。 */
          }
        }
        throw error;
      }
    },
    onMutate: async ({ parent, draft }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      const temporaryNodeId = optimisticId('node');
      const temporaryEdgeId = optimisticId('edge');
      const temporaryNode: MapNode = {
        id: temporaryNodeId,
        kb_id: kbId,
        version: 1,
        ...draft,
        chunk_refs: [],
        image_refs: [],
        meta: { created_by: 'user', optimistic: true },
      };
      const temporaryEdge: MapEdge = {
        id: temporaryEdgeId,
        src: parent.id,
        dst: temporaryNodeId,
        relation: 'contains',
      };
      if (previousGraph) {
        queryClient.setQueryData<MapGraph>(
          queryKey,
          addMapChild(previousGraph, temporaryNode, temporaryEdge),
        );
      }
      return { previousGraph, temporaryNodeId, temporaryEdgeId };
    },
    onSuccess: ({ node, edge }, _variables, context) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) =>
        replaceMapChild(graph, context.temporaryNodeId, context.temporaryEdgeId, node, edge),
      );
      notification.success({ message: '子节点已创建' });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '创建子节点失败',
        description: errorDescription(error, '画布已撤销临时节点'),
      });
    },
  });

  const updateNodeMutation = useMutation<MapNode, unknown, UpdateNodeInput, GraphMutationContext>({
    mutationFn: ({ node, draft }) =>
      client.request<MapNode>(`/map/nodes/${node.id}`, {
        method: 'PATCH',
        body: { version: node.version, ...draft },
      }),
    onMutate: async ({ node, draft }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      queryClient.setQueryData<MapGraph>(queryKey, (graph) =>
        replaceMapNode(graph, { ...node, ...draft }),
      );
      return { previousGraph };
    },
    onSuccess: (updatedNode) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceMapNode(graph, updatedNode));
      notification.success({ message: '节点已更新' });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (
        restoreConflict(
          error,
          context,
          '节点编辑冲突',
          '该节点已被其他成员修改，表单内容未保存，画布已恢复服务器最新版本。',
        )
      ) {
        return;
      }
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '节点更新失败',
        description: errorDescription(error, '画布已恢复修改前的内容'),
      });
    },
  });

  const deleteNodeMutation = useMutation<void, unknown, DeleteNodeInput, GraphMutationContext>({
    mutationFn: ({ node }) =>
      client.request<void>(`/map/nodes/${node.id}`, {
        method: 'DELETE',
      }),
    onMutate: async ({ node }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      if (previousGraph) {
        queryClient.setQueryData<MapGraph>(queryKey, removeMapNode(previousGraph, node.id));
      }
      return { previousGraph };
    },
    onSuccess: () => {
      notification.success({ message: '节点已删除' });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '节点删除失败',
        description: errorDescription(error, '画布已恢复被删除的节点'),
      });
    },
  });

  const connectNodesMutation = useMutation<
    MapEdge,
    unknown,
    ConnectNodesInput,
    EdgeMutationContext
  >({
    mutationFn: async ({ parentId, childId, previousParentEdge }) => {
      const edge = await client.request<MapEdge>('/map/edges', {
        method: 'POST',
        body: {
          kb_id: kbId,
          src: parentId,
          dst: childId,
          relation: 'contains',
        },
      });

      if (!previousParentEdge) return edge;
      try {
        await client.request<void>(`/map/edges/${previousParentEdge.id}`, { method: 'DELETE' });
        return edge;
      } catch (error) {
        try {
          await client.request<void>(`/map/edges/${edge.id}`, { method: 'DELETE' });
        } catch {
          /* 删除旧父边失败时尽力清理新边，避免服务端保留双父关系。 */
        }
        throw error;
      }
    },
    onMutate: async ({ parentId, childId }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      const temporaryEdgeId = optimisticId('edge');
      const temporaryEdge: MapEdge = {
        id: temporaryEdgeId,
        src: parentId,
        dst: childId,
        relation: 'contains',
      };
      if (previousGraph) {
        queryClient.setQueryData<MapGraph>(
          queryKey,
          replaceParentEdge(previousGraph, childId, temporaryEdge),
        );
      }
      return { previousGraph, temporaryEdgeId };
    },
    onSuccess: (edge, variables, context) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) =>
        replaceMapEdge(graph, context.temporaryEdgeId, edge),
      );
      notification.success({
        message: variables.previousParentEdge ? '父节点已更换' : '父子关系已创建',
      });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '父子关系更新失败',
        description: errorDescription(error, '画布已恢复原来的连接关系'),
      });
    },
  });

  const deleteEdgeMutation = useMutation<void, unknown, DeleteEdgeInput, GraphMutationContext>({
    mutationFn: ({ edge }) =>
      client.request<void>(`/map/edges/${edge.id}`, {
        method: 'DELETE',
      }),
    onMutate: async ({ edge }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      if (previousGraph) {
        queryClient.setQueryData<MapGraph>(queryKey, removeMapEdge(previousGraph, edge.id));
      }
      return { previousGraph };
    },
    onSuccess: () => {
      notification.success({ message: '关系已删除' });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '关系删除失败',
        description: errorDescription(error, '画布已恢复被删除的关系'),
      });
    },
  });

  const mergeNodesMutation = useMutation<
    MergeNodesResult,
    unknown,
    MergeNodesInput,
    GraphMutationContext
  >({
    mutationFn: ({ target, source }) =>
      client.request<MergeNodesResult>(`/map/nodes/${target.id}/merge`, {
        method: 'POST',
        body: {
          source_id: source.id,
          target_version: target.version,
          source_version: source.version,
        },
      }),
    onMutate: async ({ target, source }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      if (previousGraph) {
        const previouslyMerged = Array.isArray(target.meta.merged_node_ids)
          ? target.meta.merged_node_ids.filter((nodeId): nodeId is string => typeof nodeId === 'string')
          : [];
        const mergedNode: MapNode = {
          ...target,
          version: target.version + 1,
          chunk_refs: [...new Set([...target.chunk_refs, ...source.chunk_refs])],
          image_refs: [...new Set([...target.image_refs, ...source.image_refs])],
          meta: {
            ...target.meta,
            merged_node_ids: [...new Set([...previouslyMerged, source.id])],
          },
        };
        const uniqueEdges = new Map<string, MapEdge>();
        previousGraph.edges.forEach((edge) => {
          const src = edge.src === source.id ? target.id : edge.src;
          const dst = edge.dst === source.id ? target.id : edge.dst;
          if (src !== dst) uniqueEdges.set(`${src}:${dst}:${edge.relation}`, { ...edge, src, dst });
        });
        queryClient.setQueryData<MapGraph>(queryKey, {
          nodes: previousGraph.nodes
            .filter((node) => node.id !== source.id)
            .map((node) => (node.id === target.id ? mergedNode : node)),
          edges: [...uniqueEdges.values()],
        });
      }
      return { previousGraph };
    },
    onSuccess: (result) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) =>
        graph
          ? {
              nodes: graph.nodes.map((node) => (node.id === result.node.id ? result.node : node)),
              edges: result.edges,
            }
          : graph,
      );
      notification.success({ message: '节点已合并', description: '资料来源和关联关系已迁移到保留节点。' });
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);
      notification.error({
        message: '节点合并失败',
        description: errorDescription(error, '画布已恢复到合并前的状态'),
      });
    },
  });

  const savingNodeId = positionMutation.isPending
    ? positionMutation.variables?.node.id
    : updateNodeMutation.isPending
      ? updateNodeMutation.variables?.node.id
      : deleteNodeMutation.isPending
        ? deleteNodeMutation.variables?.node.id
        : mergeNodesMutation.isPending
          ? mergeNodesMutation.variables?.target.id
        : undefined;

  return {
    ...graphQuery,
    saveNodePosition: positionMutation.mutateAsync,
    createChildNode: createChildMutation.mutateAsync,
    updateNode: updateNodeMutation.mutateAsync,
    deleteNode: deleteNodeMutation.mutateAsync,
    connectNodes: connectNodesMutation.mutateAsync,
    deleteEdge: deleteEdgeMutation.mutateAsync,
    mergeNodes: mergeNodesMutation.mutateAsync,
    savingNodeId,
    operationPending:
      positionMutation.isPending ||
      createChildMutation.isPending ||
      updateNodeMutation.isPending ||
      deleteNodeMutation.isPending ||
      connectNodesMutation.isPending ||
      deleteEdgeMutation.isPending ||
      mergeNodesMutation.isPending,
  };
}
