import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { App as AntdApp } from 'antd';

import { ApiError } from '@/shared/api/client';
import type { MapGraph, MapNode } from '@/shared/api/types';
import { useApiClient } from '@/shared/hooks';

import type { MindMapPosition } from '../adapters';

interface SaveNodePositionInput {
  node: MapNode;
  position: MindMapPosition;
}

interface SaveNodePositionContext {
  previousGraph?: MapGraph;
}

function replaceNode(graph: MapGraph | undefined, node: MapNode): MapGraph | undefined {
  if (!graph) return graph;
  return {
    ...graph,
    nodes: graph.nodes.map((item) => (item.id === node.id ? node : item)),
  };
}

/** MAP 数据入口：整图查询与节点位置的乐观保存。 */
export function useMapData(kbId: string) {
  const client = useApiClient();
  const queryClient = useQueryClient();
  const { modal, notification } = AntdApp.useApp();
  const queryKey = ['map', kbId] as const;
  const graphQuery = useQuery({
    queryKey,
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });
  const positionMutation = useMutation<
    MapNode,
    unknown,
    SaveNodePositionInput,
    SaveNodePositionContext
  >({
    mutationFn: ({ node, position }) =>
      client.request<MapNode>(`/map/nodes/${node.id}`, {
        method: 'PATCH',
        body: {
          version: node.version,
          meta: { ...node.meta, position },
        },
      }),
    onMutate: async ({ node, position }) => {
      await queryClient.cancelQueries({ queryKey });
      const previousGraph = queryClient.getQueryData<MapGraph>(queryKey);
      const optimisticNode: MapNode = {
        ...node,
        meta: { ...node.meta, position },
      };
      queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceNode(graph, optimisticNode));
      return { previousGraph };
    },
    onSuccess: (updatedNode) => {
      queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceNode(graph, updatedNode));
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (error, _variables, context) => {
      if (context?.previousGraph) queryClient.setQueryData(queryKey, context.previousGraph);

      if (error instanceof ApiError && error.status === 409) {
        const detail = error.detail as { node?: MapNode } | undefined;
        if (detail?.node) {
          queryClient.setQueryData<MapGraph>(queryKey, (graph) => replaceNode(graph, detail.node!));
        }
        modal.warning({
          title: '节点位置保存冲突',
          content: '该节点已被其他成员修改，画布已恢复服务器中的最新版本，请重新拖动。',
          okText: '知道了',
        });
        return;
      }

      notification.error({
        message: '节点位置保存失败',
        description: error instanceof Error ? error.message : '画布已恢复到拖动前的位置',
      });
    },
  });

  return {
    ...graphQuery,
    saveNodePosition: positionMutation.mutateAsync,
    savingNodeId: positionMutation.isPending ? positionMutation.variables?.node.id : undefined,
  };
}
