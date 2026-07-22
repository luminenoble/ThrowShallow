import {
  DeleteOutlined,
  DisconnectOutlined,
  EditOutlined,
  InfoCircleOutlined,
  MergeCellsOutlined,
  PlusOutlined,
  UndoOutlined,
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
import { useApiClient, useKbEvents, useKbRole } from '@/shared/hooks';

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
  type MindMapPosition,
} from './adapters';
import { useMapData } from './hooks/useMapData';
import type { MapNodeDraft } from './hooks/useMapData';
import { getGraphDescendants, wouldCreateContainsCycle } from './hooks/mapGraph';
import { layoutMindMap } from './layout';
import { NodeEditorModal } from './NodeEditorModal';
import { NodeMergeModal } from './NodeMergeModal';
import { MindMapNode } from './nodes/MindMapNode';

const nodeTypes = { mindMap: MindMapNode } satisfies NodeTypes;

interface LayoutState {
  graphKey: string;
  nodes: MindMapFlowNode[];
  ready: boolean;
}

type UndoAction =
  | {
      kind: 'position';
      label: string;
      node: MapNode;
      previousPosition?: MindMapPosition;
    }
  | {
      kind: 'edit';
      label: string;
      node: MapNode;
      previousDraft: MapNodeDraft;
    };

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
    refetch,
    saveNodePosition,
    createChildNode,
    updateNode,
    deleteNode,
    connectNodes,
    deleteEdge,
    mergeNodes,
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
  const [mergeOpen, setMergeOpen] = useState(false);
  const [collapsedNodeIds, setCollapsedNodeIds] = useState<Set<string>>(() => new Set());
  const [undoAction, setUndoAction] = useState<UndoAction>();
  const layoutNodesRef = useRef<MindMapFlowNode[]>([]);
  const layoutEdgesRef = useRef<MindMapFlowEdge[]>([]);
  const pendingDragPositionsRef = useRef<Record<string, XYPosition>>({});
  const dragFrameRef = useRef<number>();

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
  const hiddenNodeIds = useMemo(() => {
    const hidden = new Set<string>();
    if (!data) return hidden;
    collapsedNodeIds.forEach((nodeId) => {
      getGraphDescendants(data.edges, nodeId).forEach((descendantId) => hidden.add(descendantId));
    });
    return hidden;
  }, [collapsedNodeIds, data]);
  const visibleMapNodes = useMemo(
    () => (data?.nodes ?? []).filter((node) => !hiddenNodeIds.has(node.id)),
    [data?.nodes, hiddenNodeIds],
  );
  const visibleMapEdges = useMemo(() => {
    const visibleIds = new Set(visibleMapNodes.map((node) => node.id));
    return (data?.edges ?? []).filter((edge) => visibleIds.has(edge.src) && visibleIds.has(edge.dst));
  }, [data?.edges, visibleMapNodes]);
  const selectedNode = useMemo(
    () => data?.nodes.find((node) => node.id === selectedNodeId),
    [data?.nodes, selectedNodeId],
  );
  const selectedEdge = useMemo(
    () => data?.edges.find((edge) => edge.id === selectedEdgeId),
    [data?.edges, selectedEdgeId],
  );
  const layoutInputNodes = useMemo(() => {
    const contentNodes = toFlowNodes(visibleMapNodes);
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
  }, [chapterNodes.length, data?.nodes.length, kb?.name, kbId, visibleMapNodes]);
  const flowEdges = useMemo(
    () => [...createOverviewFlowEdges(chapterNodes), ...toFlowEdges(visibleMapEdges)],
    [chapterNodes, visibleMapEdges],
  );
  const graphKey = useMemo(
    () =>
      `${kbId}::${layoutInputNodes.map((node) => node.id).join('|')}::${flowEdges
        .map((edge) => `${edge.source}>${edge.target}`)
        .join('|')}`,
    [flowEdges, kbId, layoutInputNodes],
  );
  layoutNodesRef.current = layoutInputNodes;
  layoutEdgesRef.current = flowEdges;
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
          hasChildren: data?.edges.some((edge) => edge.src === node.data.mapNode.id),
          collapsed: collapsedNodeIds.has(node.id),
          onToggleChildren: (mapNode: MapNode) => {
            setCollapsedNodeIds((current) => {
              const next = new Set(current);
              if (next.has(mapNode.id)) next.delete(mapNode.id);
              else next.add(mapNode.id);
              return next;
            });
          },
        },
      })),
    [
      canEdit,
      collapsedNodeIds,
      data?.edges,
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
        .then((edge) => {
          setSelectedEdgeId(edge.id);
          setUndoAction(undefined);
        })
        .catch(() => undefined);
    },
    [connectNodes, data, isValidNodeConnection],
  );

  const handleNodesChange: OnNodesChange<MindMapFlowNode> = useCallback((changes) => {
    changes.forEach((change) => {
      if (
        change.type !== 'position' ||
        !change.position ||
        change.id === MINDMAP_OVERVIEW_NODE_ID
      ) {
        return;
      }
      pendingDragPositionsRef.current[change.id] = change.position;
    });

    if (dragFrameRef.current !== undefined) return;
    dragFrameRef.current = requestAnimationFrame(() => {
      const pending = pendingDragPositionsRef.current;
      pendingDragPositionsRef.current = {};
      dragFrameRef.current = undefined;
      if (Object.keys(pending).length > 0) {
        setDragPositions((current) => ({ ...current, ...pending }));
      }
    });
  }, []);

  const handleNodeDragStop: OnNodeDrag<MindMapFlowNode> = useCallback(
    (_event, node) => {
      if (!canEdit || isMindMapOverviewNode(node) || savingNodeId) return;

      delete pendingDragPositionsRef.current[node.id];
      const previousPosition = getMapNodePosition(node.data.mapNode);
      void saveNodePosition({ node: node.data.mapNode, position: node.position })
        .then((updatedNode) => {
          setUndoAction({
            kind: 'position',
            label: `移动“${updatedNode.title}”`,
            node: updatedNode,
            previousPosition,
          });
        })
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

  useEffect(
    () => () => {
      if (dragFrameRef.current !== undefined) cancelAnimationFrame(dragFrameRef.current);
    },
    [],
  );

  const handleEditorSubmit = useCallback(
    async (draft: MapNodeDraft) => {
      if (!selectedNode || !editorMode) return;
      try {
        if (editorMode === 'create') {
          const created = await createChildNode({ parent: selectedNode, draft });
          setUndoAction(undefined);
          setSelectedNodeId(created.node.id);
          onNodeSelect?.(created.node);
        } else {
          const previousDraft: MapNodeDraft = {
            title: selectedNode.title,
            summary_md: selectedNode.summary_md,
            node_type: selectedNode.node_type,
          };
          const updated = await updateNode({ node: selectedNode, draft });
          setUndoAction({
            kind: 'edit',
            label: `编辑“${updated.title}”`,
            node: updated,
            previousDraft,
          });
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
      setUndoAction(undefined);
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
      setUndoAction(undefined);
      setSelectedEdgeId(undefined);
    } catch {
      /* useMapData 已恢复关系并展示错误。 */
    }
  }, [deleteEdge, selectedEdge]);

  const handleMerge = useCallback(
    async (source: MapNode) => {
      if (!selectedNode) return;
      try {
        const result = await mergeNodes({ target: selectedNode, source });
        setUndoAction(undefined);
        setSelectedNodeId(result.node.id);
        setMergeOpen(false);
        onNodeSelect?.(result.node);
      } catch {
        /* useMapData 会恢复乐观更新并展示错误。 */
      }
    },
    [mergeNodes, onNodeSelect, selectedNode],
  );

  const handleUndo = useCallback(async () => {
    if (!undoAction || operationPending) return;

    try {
      const restored =
        undoAction.kind === 'position'
          ? await saveNodePosition({
              node: undoAction.node,
              position: undoAction.previousPosition,
            })
          : await updateNode({
              node: undoAction.node,
              draft: undoAction.previousDraft,
            });
      setUndoAction(undefined);
      setSelectedNodeId(restored.id);
      onNodeSelect?.(restored);
    } catch {
      /* useMapData 会处理版本冲突、恢复缓存并显示错误。 */
    }
  }, [onNodeSelect, operationPending, saveNodePosition, undoAction, updateNode]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.key.toLowerCase() !== 'z') {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (
        target?.isContentEditable ||
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT'
      ) {
        return;
      }
      if (!undoAction || operationPending) return;
      event.preventDefault();
      void handleUndo();
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleUndo, operationPending, undoAction]);

  const handleMapEvents = useCallback(
    (events: { event_type: string }[]) => {
      if (events.some((event) => event.event_type === 'map.node_changed')) {
        void refetch();
      }
    },
    [refetch],
  );

  useKbEvents(kbId, handleMapEvents);

  useEffect(() => {
    if (selectedNodeId && !visibleMapNodes.some((node) => node.id === selectedNodeId)) {
      setSelectedNodeId(undefined);
      setEditorMode(null);
    }
  }, [selectedNodeId, visibleMapNodes]);

  useEffect(() => {
    if (selectedEdgeId && !data?.edges.some((edge) => edge.id === selectedEdgeId)) {
      setSelectedEdgeId(undefined);
    }
  }, [data?.edges, selectedEdgeId]);

  useEffect(() => {
    let cancelled = false;
    const nodes = layoutNodesRef.current;
    const edges = layoutEdgesRef.current;
    setLayoutState({ graphKey, nodes, ready: nodes.length === 0 });

    if (nodes.length === 0) return () => undefined;

    void layoutMindMap(nodes, edges)
      .then((positioned) => {
        if (!cancelled) setLayoutState({ graphKey, nodes: positioned, ready: true });
      })
      .catch(() => {
        if (!cancelled) setLayoutState({ graphKey, nodes, ready: true });
      });

    return () => {
      cancelled = true;
    };
  }, [graphKey]);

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
        autoPanOnNodeDrag={false}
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
              <Tooltip title={selectedNode ? '将同类型的相近节点合并到当前节点' : '请先选择保留节点'}>
                <Button
                  size="small"
                  icon={<MergeCellsOutlined />}
                  disabled={!selectedNode || selectedNode.node_type === 'chapter' || operationPending}
                  onClick={() => setMergeOpen(true)}
                >
                  合并节点
                </Button>
              </Tooltip>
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
          <Tooltip
            title={undoAction ? `撤销：${undoAction.label}（Ctrl + Z）` : '暂无可撤销的移动或编辑'}
          >
            <Button
              size="small"
              icon={<UndoOutlined />}
              disabled={!undoAction || operationPending}
              onClick={() => void handleUndo()}
            >
              撤销
            </Button>
          </Tooltip>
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

      <NodeMergeModal
        target={selectedNode}
        nodes={data.nodes}
        open={mergeOpen}
        confirmLoading={operationPending}
        onCancel={() => setMergeOpen(false)}
        onConfirm={handleMerge}
      />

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
