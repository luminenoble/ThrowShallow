import { useQuery } from '@tanstack/react-query';
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  ReactFlow,
  type NodeMouseHandler,
  type NodeTypes,
  type ReactFlowInstance,
} from '@xyflow/react';
import { Space, Spin, Typography, theme } from 'antd';
import { useCallback, useEffect, useMemo, useState } from 'react';

import '@xyflow/react/dist/style.css';

import type { Kb, MapGraph, MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';

import {
  MINDMAP_OVERVIEW_NODE_ID,
  createOverviewFlowEdges,
  createOverviewFlowNode,
  isMindMapOverviewNode,
  toFlowEdges,
  toFlowNodes,
  type MindMapFlowEdge,
  type MindMapFlowNode,
} from './adapters';
import { layoutMindMap } from './layout';
import { MindMapNode } from './nodes/MindMapNode';

const nodeTypes = { mindMap: MindMapNode } satisfies NodeTypes;

interface LayoutState {
  graphKey: string;
  nodes: MindMapFlowNode[];
  ready: boolean;
}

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
  const [layoutState, setLayoutState] = useState<LayoutState>({
    graphKey: '',
    nodes: [],
    ready: false,
  });
  const { data, isLoading } = useQuery({
    queryKey: ['map', kbId],
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });
  const { data: kb } = useQuery({
    queryKey: ['kb', kbId],
    queryFn: () => client.request<Kb>(`/kbs/${kbId}`),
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

  const chapterNodes = useMemo(
    () => (data?.nodes ?? []).filter((node) => node.node_type === 'chapter'),
    [data?.nodes],
  );
  const layoutInputNodes = useMemo(() => {
    const contentNodes = toFlowNodes(data?.nodes ?? []);
    if (contentNodes.length === 0) return contentNodes;

    return [
      createOverviewFlowNode(
        kbId,
        kb?.name ?? '知识库总览',
        chapterNodes.length,
        contentNodes.length,
      ),
      ...contentNodes,
    ];
  }, [chapterNodes.length, data?.nodes, kb?.name, kbId]);
  const flowEdges = useMemo(
    () => [...createOverviewFlowEdges(chapterNodes), ...toFlowEdges(data?.edges ?? [])],
    [chapterNodes, data?.edges],
  );
  const graphKey = useMemo(
    () =>
      `${layoutInputNodes.map((node) => node.id).join('|')}::${flowEdges
        .map((edge) => `${edge.source}>${edge.target}`)
        .join('|')}`,
    [flowEdges, layoutInputNodes],
  );
  const positionedNodes = layoutState.graphKey === graphKey ? layoutState.nodes : layoutInputNodes;
  const flowNodes = useMemo(
    () =>
      positionedNodes.map((node) => ({
        ...node,
        data: {
          ...node.data,
          focused: node.id === focusNodeId,
          onSourceJump: (mapNode: MapNode) => void jumpSource(mapNode),
        },
      })),
    [focusNodeId, jumpSource, positionedNodes],
  );
  const renderedEdges = useMemo(() => {
    const nodesById = new Map(flowNodes.map((node) => [node.id, node]));

    return flowEdges.map((edge) => {
      if (edge.source !== MINDMAP_OVERVIEW_NODE_ID) return edge;

      const direction = nodesById.get(edge.target)?.data.branchDirection ?? 'RIGHT';
      return {
        ...edge,
        sourceHandle: direction === 'LEFT' ? 'source-left' : 'source-right',
        targetHandle: 'target',
        markerEnd: { type: MarkerType.ArrowClosed, color: token.colorPrimaryBorderHover },
        style: {
          stroke: token.colorPrimaryBorderHover,
          strokeWidth: 2,
          strokeDasharray: '8 6',
        },
      };
    });
  }, [flowEdges, flowNodes, token.colorPrimaryBorderHover]);
  const layoutReady = layoutState.graphKey === graphKey && layoutState.ready;

  const handleNodeClick: NodeMouseHandler<MindMapFlowNode> = useCallback(
    (_event, node) => {
      if (!isMindMapOverviewNode(node)) onNodeSelect?.(node.data.mapNode);
    },
    [onNodeSelect],
  );

  useEffect(() => {
    let cancelled = false;
    setLayoutState({ graphKey, nodes: layoutInputNodes, ready: layoutInputNodes.length === 0 });

    if (layoutInputNodes.length === 0) return () => undefined;

    void layoutMindMap(layoutInputNodes, flowEdges)
      .then((nodes) => {
        if (!cancelled) setLayoutState({ graphKey, nodes, ready: true });
      })
      .catch(() => {
        if (!cancelled) setLayoutState({ graphKey, nodes: layoutInputNodes, ready: true });
      });

    return () => {
      cancelled = true;
    };
  }, [flowEdges, graphKey, layoutInputNodes]);

  useEffect(() => {
    if (!flowInstance || !layoutReady || focusNodeId || flowNodes.length === 0) return;

    const frame = requestAnimationFrame(() => {
      void flowInstance.fitView({ padding: 0.1, maxZoom: 1, duration: 300 });
    });
    return () => cancelAnimationFrame(frame);
  }, [flowInstance, flowNodes.length, focusNodeId, layoutReady]);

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
    <div
      style={{
        width: '100%',
        height: '100%',
        position: 'relative',
        overflow: 'hidden',
        background: token.colorBgLayout,
      }}
    >
      <ReactFlow<MindMapFlowNode, MindMapFlowEdge>
        nodes={flowNodes}
        edges={renderedEdges}
        nodeTypes={nodeTypes}
        onInit={setFlowInstance}
        onNodeClick={handleNodeClick}
        fitView
        fitViewOptions={{ padding: 0.1, maxZoom: 1 }}
        minZoom={0.2}
        maxZoom={2}
        nodesConnectable={false}
        onlyRenderVisibleElements
        defaultEdgeOptions={{
          style: { stroke: token.colorTextQuaternary, strokeWidth: 1.5 },
        }}
        style={{ opacity: layoutReady ? 1 : 0, transition: 'opacity 180ms ease' }}
      >
        <Background
          variant={BackgroundVariant.Dots}
          gap={20}
          size={1}
          color={token.colorFillSecondary}
        />
        <Controls position="bottom-right" showInteractive={false} />
      </ReactFlow>

      {!layoutReady && (
        <Space
          direction="vertical"
          align="center"
          size={token.marginSM}
          style={{
            position: 'absolute',
            inset: 0,
            zIndex: 2,
            justifyContent: 'center',
            pointerEvents: 'none',
            background: token.colorBgLayout,
          }}
        >
          <Spin size="small" />
          <Typography.Text type="secondary">正在整理导图布局…</Typography.Text>
        </Space>
      )}
    </div>
  );
}
