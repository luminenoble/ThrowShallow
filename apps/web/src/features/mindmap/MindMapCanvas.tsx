import {
  DeleteOutlined,
  DisconnectOutlined,
  EditOutlined,
  InfoCircleOutlined,
  PlusOutlined,
} from '@ant-design/icons';
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  ReactFlow,
  type Connection,
  type EdgeMouseHandler,
  type IsValidConnection,
  type OnConnect,
  type OnNodeDrag,
  type NodeMouseHandler,
  type NodeTypes,
  type OnNodesChange,
  type ReactFlowInstance,
  type XYPosition,
} from '@xyflow/react';
import { Button, Popconfirm, Space, Spin, Tooltip, Typography, theme } from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import '@xyflow/react/dist/style.css';

import type { MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient, useKbRole } from '@/shared/hooks';

import {
  MINDMAP_OVERVIEW_NODE_ID,
  createOverviewFlowEdges,
  createOverviewFlowNode,
  getMapNodePosition,
  isMindMapOverviewNode,
  toFlowEdges,
  toFlowNodes,
  type MindMapFlowEdge,
  type MindMapFlowNode,
} from './adapters';
import { useMapData } from './hooks/useMapData';
import type { MapNodeDraft } from './hooks/useMapData';
import { wouldCreateContainsCycle } from './hooks/mapGraph';
import { layoutMindMap } from './layout';
import { NodeEditorModal } from './NodeEditorModal';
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
  const { kb, can } = useKbRole(kbId);
  const {
    data,
    isLoading,
    saveNodePosition,
    createChildNode,
    updateNode,
    deleteNode,
    connectNodes,
    deleteEdge,
    savingNodeId,
    operationPending,
  } = useMapData(kbId);
  const canEdit = can('editor');
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<
    MindMapFlowNode,
    MindMapFlowEdge
  > | null>(null);
  const [layoutState, setLayoutState] = useState<LayoutState>({
    graphKey: '',
    nodes: [],
    ready: false,
  });
  const [dragPositions, setDragPositions] = useState<Record<string, XYPosition>>({});
  const [selectedNodeId, setSelectedNodeId] = useState<string>();
  const [selectedEdgeId, setSelectedEdgeId] = useState<string>();
  const [editorMode, setEditorMode] = useState<'create' | 'edit' | null>(null);
  const layoutRequestKeyRef = useRef('');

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
  const selectedNode = useMemo(
    () => data?.nodes.find((node) => node.id === selectedNodeId),
    [data?.nodes, selectedNodeId],
  );
  const selectedEdge = useMemo(
    () => data?.edges.find((edge) => edge.id === selectedEdgeId),
    [data?.edges, selectedEdgeId],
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
      `${kbId}::${layoutInputNodes.map((node) => node.id).join('|')}::${flowEdges
        .map((edge) => `${edge.source}>${edge.target}`)
        .join('|')}`,
    [flowEdges, kbId, layoutInputNodes],
  );
  const positionedNodes = useMemo(() => {
    if (layoutState.graphKey !== graphKey) return layoutInputNodes;

    const latestNodes = new Map(layoutInputNodes.map((node) => [node.id, node]));
    return layoutState.nodes.map((node) => {
      const latestNode = latestNodes.get(node.id);
      if (!latestNode) return node;
      return {
        ...node,
        position: getMapNodePosition(latestNode.data.mapNode) ?? node.position,
        data: {
          ...latestNode.data,
          branchDirection: node.data.branchDirection,
        },
      };
    });
  }, [graphKey, layoutInputNodes, layoutState.graphKey, layoutState.nodes]);
  const flowNodes = useMemo(
    () =>
      positionedNodes.map((node) => ({
        ...node,
        position: dragPositions[node.id] ?? node.position,
        selected: node.id === selectedNodeId,
        draggable: !isMindMapOverviewNode(node) && canEdit && !operationPending,
        connectable: !isMindMapOverviewNode(node) && canEdit && !operationPending,
        data: {
          ...node.data,
          focused: node.id === focusNodeId,
          saving: node.id === savingNodeId || node.data.mapNode.meta.optimistic === true,
          onSourceJump: (mapNode: MapNode) => void jumpSource(mapNode),
        },
      })),
    [
      canEdit,
      dragPositions,
      focusNodeId,
      jumpSource,
      operationPending,
      positionedNodes,
      savingNodeId,
      selectedNodeId,
    ],
  );
  const renderedEdges = useMemo(() => {
    const nodesById = new Map(flowNodes.map((node) => [node.id, node]));

    return flowEdges.map((edge) => {
      if (edge.source !== MINDMAP_OVERVIEW_NODE_ID) {
        const selected = edge.id === selectedEdgeId;
        return {
          ...edge,
          selected,
          selectable: canEdit,
          deletable: false,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: selected ? token.colorPrimary : token.colorTextQuaternary,
          },
          style: selected
            ? { stroke: token.colorPrimary, strokeWidth: 2.5 }
            : { stroke: token.colorTextQuaternary, strokeWidth: 1.5 },
        };
      }

      const direction = nodesById.get(edge.target)?.data.branchDirection ?? 'RIGHT';
      return {
        ...edge,
        selected: false,
        selectable: false,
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
  }, [canEdit, flowEdges, flowNodes, selectedEdgeId, token]);
  const layoutReady = layoutState.graphKey === graphKey && layoutState.ready;

  const handleNodeClick: NodeMouseHandler<MindMapFlowNode> = useCallback(
    (_event, node) => {
      if (isMindMapOverviewNode(node)) {
        setSelectedNodeId(undefined);
        return;
      }
      setSelectedNodeId(node.id);
      setSelectedEdgeId(undefined);
      onNodeSelect?.(node.data.mapNode);
    },
    [onNodeSelect],
  );

  const handleEdgeClick: EdgeMouseHandler<MindMapFlowEdge> = useCallback((_event, edge) => {
    if (edge.source === MINDMAP_OVERVIEW_NODE_ID) return;
    setSelectedEdgeId(edge.id);
    setSelectedNodeId(undefined);
    setEditorMode(null);
  }, []);

  const isValidNodeConnection: IsValidConnection<MindMapFlowEdge> = useCallback(
    (connection: Connection | MindMapFlowEdge) => {
      if (!canEdit || operationPending || !data) return false;
      const { source, target } = connection;
      if (
        !source ||
        !target ||
        source === MINDMAP_OVERVIEW_NODE_ID ||
        target === MINDMAP_OVERVIEW_NODE_ID ||
        !data.nodes.some((node) => node.id === source) ||
        !data.nodes.some((node) => node.id === target)
      ) {
        return false;
      }
      if (
        data.edges.some(
          (edge) => edge.src === source && edge.dst === target && edge.relation === 'contains',
        )
      ) {
        return false;
      }
      return !wouldCreateContainsCycle(data.edges, source, target);
    },
    [canEdit, data, operationPending],
  );

  const handleConnect: OnConnect = useCallback(
    (connection) => {
      if (!data || !isValidNodeConnection(connection)) return;
      const previousParentEdge = data.edges.find(
        (edge) => edge.dst === connection.target && edge.relation === 'contains',
      );
      void connectNodes({
        parentId: connection.source,
        childId: connection.target,
        previousParentEdge,
      })
        .then((edge) => setSelectedEdgeId(edge.id))
        .catch(() => undefined);
    },
    [connectNodes, data, isValidNodeConnection],
  );

  const handleNodesChange: OnNodesChange<MindMapFlowNode> = useCallback((changes) => {
    setDragPositions((current) => {
      let next = current;
      changes.forEach((change) => {
        if (
          change.type !== 'position' ||
          !change.position ||
          change.id === MINDMAP_OVERVIEW_NODE_ID
        ) {
          return;
        }
        if (next === current) next = { ...current };
        next[change.id] = change.position;
      });
      return next;
    });
  }, []);

  const handleNodeDragStop: OnNodeDrag<MindMapFlowNode> = useCallback(
    (_event, node) => {
      if (!canEdit || isMindMapOverviewNode(node) || savingNodeId) return;

      void saveNodePosition({ node: node.data.mapNode, position: node.position })
        .catch(() => undefined)
        .finally(() => {
          setDragPositions((current) => {
            const next = { ...current };
            delete next[node.id];
            return next;
          });
        });
    },
    [canEdit, saveNodePosition, savingNodeId],
  );

  const handleEditorSubmit = useCallback(
    async (draft: MapNodeDraft) => {
      if (!selectedNode || !editorMode) return;
      try {
        if (editorMode === 'create') {
          const created = await createChildNode({ parent: selectedNode, draft });
          setSelectedNodeId(created.node.id);
          onNodeSelect?.(created.node);
        } else {
          const updated = await updateNode({ node: selectedNode, draft });
          onNodeSelect?.(updated);
        }
        setEditorMode(null);
      } catch {
        /* useMapData 已负责回滚和错误提示，保留表单供用户修改后重试。 */
      }
    },
    [createChildNode, editorMode, onNodeSelect, selectedNode, updateNode],
  );

  const handleDeleteSelected = useCallback(async () => {
    if (!selectedNode || !data) return;
    const parentId = data.edges.find((edge) => edge.dst === selectedNode.id)?.src;
    const fallbackNode =
      data.nodes.find((node) => node.id === parentId) ??
      data.nodes.find((node) => node.id !== selectedNode.id);
    try {
      await deleteNode({ node: selectedNode });
      setSelectedNodeId(fallbackNode?.id);
      if (fallbackNode) onNodeSelect?.(fallbackNode);
    } catch {
      /* useMapData 已恢复节点并展示错误。 */
    }
  }, [data, deleteNode, onNodeSelect, selectedNode]);

  const handleDeleteSelectedEdge = useCallback(async () => {
    if (!selectedEdge) return;
    try {
      await deleteEdge({ edge: selectedEdge });
      setSelectedEdgeId(undefined);
    } catch {
      /* useMapData 已恢复关系并展示错误。 */
    }
  }, [deleteEdge, selectedEdge]);

  useEffect(() => {
    if (selectedNodeId && !data?.nodes.some((node) => node.id === selectedNodeId)) {
      setSelectedNodeId(undefined);
      setEditorMode(null);
    }
  }, [data?.nodes, selectedNodeId]);

  useEffect(() => {
    if (selectedEdgeId && !data?.edges.some((edge) => edge.id === selectedEdgeId)) {
      setSelectedEdgeId(undefined);
    }
  }, [data?.edges, selectedEdgeId]);

  useEffect(() => {
    if (layoutRequestKeyRef.current === graphKey) return () => undefined;
    layoutRequestKeyRef.current = graphKey;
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
        onNodesChange={handleNodesChange}
        onNodeClick={handleNodeClick}
        onEdgeClick={handleEdgeClick}
        onConnect={handleConnect}
        isValidConnection={isValidNodeConnection}
        onPaneClick={() => {
          setSelectedNodeId(undefined);
          setSelectedEdgeId(undefined);
        }}
        onNodeDragStop={handleNodeDragStop}
        fitView
        fitViewOptions={{ padding: 0.1, maxZoom: 1 }}
        minZoom={0.2}
        maxZoom={2}
        nodesDraggable={canEdit && !operationPending}
        nodesConnectable={canEdit && !operationPending}
        edgesFocusable={canEdit}
        deleteKeyCode={null}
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

      {canEdit && (
        <Space
          className="nodrag nopan nowheel"
          size={token.marginXS}
          style={{
            position: 'absolute',
            insetBlockStart: token.marginMD,
            insetInlineStart: token.marginMD,
            zIndex: 3,
            padding: token.paddingXS,
            background: token.colorBgElevated,
            border: `1px solid ${token.colorBorderSecondary}`,
            borderRadius: token.borderRadiusLG,
            boxShadow: token.boxShadowTertiary,
          }}
        >
          {selectedEdge ? (
            <Popconfirm
              title="删除这条关系？"
              description="节点本身会保留，仅移除两者之间的连接。"
              okText="删除"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              disabled={operationPending}
              onConfirm={() => void handleDeleteSelectedEdge()}
            >
              <Button danger size="small" icon={<DisconnectOutlined />} disabled={operationPending}>
                删除关系
              </Button>
            </Popconfirm>
          ) : (
            <>
              <Tooltip title={selectedNode ? `在“${selectedNode.title}”下创建` : '请先选择父节点'}>
                <Button
                  size="small"
                  icon={<PlusOutlined />}
                  disabled={!selectedNode || operationPending}
                  onClick={() => setEditorMode('create')}
                >
                  新增子节点
                </Button>
              </Tooltip>
              <Button
                size="small"
                icon={<EditOutlined />}
                disabled={!selectedNode || operationPending}
                onClick={() => setEditorMode('edit')}
              >
                编辑
              </Button>
              <Popconfirm
                title="删除这个节点？"
                description="与该节点直接相连的边也会一并删除，此操作暂不支持撤销。"
                okText="删除"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                disabled={!selectedNode || operationPending}
                onConfirm={() => void handleDeleteSelected()}
              >
                <Button
                  danger
                  size="small"
                  icon={<DeleteOutlined />}
                  disabled={!selectedNode || operationPending}
                >
                  删除
                </Button>
              </Popconfirm>
            </>
          )}
          <Tooltip title="从父节点外侧圆点拖到子节点内侧圆点，可创建关系或更换父节点；不允许形成环路。">
            <Button
              type="text"
              size="small"
              aria-label="连线操作说明"
              icon={<InfoCircleOutlined />}
            />
          </Tooltip>
        </Space>
      )}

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

      <NodeEditorModal
        mode={editorMode}
        node={editorMode === 'edit' ? selectedNode : undefined}
        parentTitle={editorMode === 'create' ? selectedNode?.title : undefined}
        confirmLoading={operationPending}
        onCancel={() => {
          if (!operationPending) setEditorMode(null);
        }}
        onSubmit={(draft) => void handleEditorSubmit(draft)}
      />
    </div>
  );
}
