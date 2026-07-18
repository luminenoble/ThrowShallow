import { useQuery } from '@tanstack/react-query';
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  type NodeMouseHandler,
  type NodeTypes,
  type ReactFlowInstance,
} from '@xyflow/react';
import { theme } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';

import '@xyflow/react/dist/style.css';

import type { MapGraph, MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';

import { toFlowEdges, toFlowNodes, type MindMapFlowEdge, type MindMapFlowNode } from './adapters';
import { MindMapNode } from './nodes/MindMapNode';

const nodeTypes = { mindMap: MindMapNode } satisfies NodeTypes;

export interface MindMapCanvasProps {
  kbId: string;
  onNodeSelect?: (node: MapNode) => void;
  onSourceJump?: (anchor: SourceAnchor) => void;
  focusNodeId?: string;
}

/** MAP 画布：加载图数据并通过 React Flow 渲染节点、关系和基础交互。 */
export function MindMapCanvas({
  kbId,
  onNodeSelect,
  onSourceJump,
  focusNodeId,
}: MindMapCanvasProps) {
  const client = useApiClient();
  const { token } = theme.useToken();
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<
    MindMapFlowNode,
    MindMapFlowEdge
  > | null>(null);
  const { data, isLoading } = useQuery({
    queryKey: ['map', kbId],
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });

  const jumpSource = useCallback(
    async (node: MapNode) => {
      const res = await client.request<{ anchors: SourceAnchor[] }>(
        `/map/nodes/${node.id}/sources`,
      );
      if (res.anchors[0]) onSourceJump?.(res.anchors[0]);
    },
    [client, onSourceJump],
  );

  const flowNodes = useMemo(
    () =>
      toFlowNodes(data?.nodes ?? [], {
        focusNodeId,
        onSourceJump: (node) => void jumpSource(node),
      }),
    [data?.nodes, focusNodeId, jumpSource],
  );
  const flowEdges = useMemo(() => toFlowEdges(data?.edges ?? []), [data?.edges]);

  const handleNodeClick: NodeMouseHandler<MindMapFlowNode> = useCallback(
    (_event, node) => onNodeSelect?.(node.data.mapNode),
    [onNodeSelect],
  );

  useEffect(() => {
    if (!flowInstance || !focusNodeId || !flowNodes.some((node) => node.id === focusNodeId)) return;

    void flowInstance.fitView({
      nodes: [{ id: focusNodeId }],
      duration: 400,
      padding: 0.8,
      maxZoom: 1.2,
    });
  }, [flowInstance, flowNodes, focusNodeId]);

  if (isLoading) return <LoadingState tip="加载导图…" />;
  if (!data || data.nodes.length === 0)
    return <EmptyState description="该库还没有导图，去资料页上传后重建" />;

  return (
    <div style={{ width: '100%', height: '100%', background: token.colorBgLayout }}>
      <ReactFlow<MindMapFlowNode, MindMapFlowEdge>
        nodes={flowNodes}
        edges={flowEdges}
        nodeTypes={nodeTypes}
        onInit={setFlowInstance}
        onNodeClick={handleNodeClick}
        fitView
        fitViewOptions={{ padding: 0.15, maxZoom: 1 }}
        minZoom={0.1}
        maxZoom={2}
        nodesConnectable={false}
        onlyRenderVisibleElements
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
