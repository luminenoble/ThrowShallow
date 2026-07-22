import { InfoCircleOutlined, MenuUnfoldOutlined, MessageOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { Button, Drawer, Layout, Segmented, Tag, Typography } from 'antd';
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import type { MapGraph, MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, SourceViewer } from '@/shared/components';
import { useApiClient, useMediaQuery } from '@/shared/hooks';
import { NODE_TYPE_COLORS, NODE_TYPE_LABELS, NODE_TYPE_SURFACES } from '@/shared/theme';
import { MindMapCanvas } from '@/features/mindmap/MindMapCanvas';
import { QaPanel } from '@/features/qa/QaPanel';

const { Sider, Content } = Layout;

function ChapterNavigation({
  nodes,
  selectedId,
  onSelect,
}: {
  nodes: MapNode[];
  selectedId?: string;
  onSelect: (nodeId: string) => void;
}) {
  return (
    <div className="ra-chapter-panel">
      <div className="ra-panel-heading">
        <div>
          <span className="ra-panel-eyebrow">OUTLINE</span>
          <Typography.Text strong>课程章节</Typography.Text>
          <Typography.Text type="secondary" className="ra-panel-caption">
            快速定位知识脉络
          </Typography.Text>
        </div>
        <Tag className="ra-panel-count" bordered={false}>
          {nodes.length}
        </Tag>
      </div>
      {nodes.length === 0 ? (
        <EmptyState description="暂无章节节点" />
      ) : (
        <nav className="ra-chapter-list" aria-label="课程章节">
          {nodes.map((node, index) => (
            <Button
              key={node.id}
              type="text"
              block
              className={node.id === selectedId ? 'ra-chapter-item is-active' : 'ra-chapter-item'}
              onClick={() => onSelect(node.id)}
            >
              <span className="ra-chapter-index">{String(index + 1).padStart(2, '0')}</span>
              <span className="ra-chapter-title">{node.title}</span>
            </Button>
          ))}
        </nav>
      )}
    </div>
  );
}

function NodeDetail({
  kbId,
  nodeId,
  onSourceJump,
}: {
  kbId: string;
  nodeId?: string;
  onSourceJump: (anchor: SourceAnchor) => void;
}) {
  const client = useApiClient();
  const graph = useQuery({
    queryKey: ['map', kbId],
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });
  const sources = useQuery({
    queryKey: ['sources', nodeId],
    enabled: Boolean(nodeId),
    queryFn: () => client.request<{ anchors: SourceAnchor[] }>(`/map/nodes/${nodeId}/sources`),
  });
  const node = graph.data?.nodes.find((item) => item.id === nodeId);

  if (!nodeId || !node) return <EmptyState description="选择节点后查看知识详情" />;
  return (
    <div className="ra-node-detail">
      <Tag
        className="ra-node-type-tag"
        bordered={false}
        style={{
          color: NODE_TYPE_COLORS[node.node_type],
          background: NODE_TYPE_SURFACES[node.node_type],
        }}
      >
        {NODE_TYPE_LABELS[node.node_type]}
      </Tag>
      <Typography.Title level={4}>{node.title}</Typography.Title>
      <Typography.Paragraph className="ra-node-summary">{node.summary_md}</Typography.Paragraph>
      <div className="ra-detail-section-title">
        <Typography.Text strong>原文溯源</Typography.Text>
        <Typography.Text type="secondary">{sources.data?.anchors.length ?? 0} 处</Typography.Text>
      </div>
      <div className="ra-source-list">
        {(sources.data?.anchors ?? []).map((anchor, index) => (
          <Button
            key={`${anchor.doc_id}-${anchor.page_no}-${index}`}
            type="text"
            block
            className="ra-source-item"
            onClick={() => onSourceJump(anchor)}
          >
            <span>第 {anchor.page_no} 页</span>
            <Typography.Text type="secondary" ellipsis>
              {anchor.quote || '查看对应原文'}
            </Typography.Text>
          </Button>
        ))}
      </div>
    </div>
  );
}

export function MapWorkspace() {
  const { id = '' } = useParams();
  const client = useApiClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const isDesktop = useMediaQuery('(min-width: 1280px)');
  const nodeId = searchParams.get('node') ?? undefined;
  const panel = searchParams.get('panel') === 'qa' ? 'qa' : 'detail';
  const viewer = searchParams.get('viewer');
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);
  const [chaptersOpen, setChaptersOpen] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);

  const patch = (values: Record<string, string | undefined>) => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(values)) {
      if (value === undefined) next.delete(key);
      else next.set(key, value);
    }
    setSearchParams(next);
  };

  const openViewer = (source: SourceAnchor) => {
    setAnchor(source);
    patch({ viewer: `${source.doc_id}:${source.page_no}` });
  };

  const selectNode = (selectedNodeId: string) => {
    patch({ node: selectedNodeId, panel: 'detail' });
    if (!isDesktop) setContextOpen(true);
  };

  const graph = useQuery({
    queryKey: ['map', id],
    queryFn: () => client.request<MapGraph>(`/kbs/${id}/map`),
  });
  const chapterNodes = graph.data?.nodes.filter((node) => node.node_type === 'chapter') ?? [];

  const chapterPanel = (
    <ChapterNavigation
      nodes={chapterNodes}
      selectedId={nodeId}
      onSelect={(selectedNodeId) => {
        selectNode(selectedNodeId);
        setChaptersOpen(false);
      }}
    />
  );

  const contextPanel = (
    <div className="ra-context-panel">
      <div className="ra-context-switcher">
        <div className="ra-context-heading">
          <span className="ra-panel-eyebrow">INSPECTOR</span>
          <Typography.Text strong>知识上下文</Typography.Text>
        </div>
        <Segmented
          block
          value={panel}
          onChange={(value) => patch({ panel: String(value) })}
          options={[
            { label: '节点详情', value: 'detail', icon: <InfoCircleOutlined /> },
            { label: 'AI 问答', value: 'qa', icon: <MessageOutlined /> },
          ]}
        />
      </div>
      <div className="ra-context-content">
        {panel === 'qa' ? (
          <QaPanel
            kbId={id}
            onCitationClick={(citationNodeId, source) => {
              patch({ node: citationNodeId, panel: 'detail' });
              if (source) openViewer(source);
            }}
            onAdopted={(adoptedNodeId) => patch({ node: adoptedNodeId })}
          />
        ) : (
          <NodeDetail kbId={id} nodeId={nodeId} onSourceJump={openViewer} />
        )}
      </div>
    </div>
  );

  return (
    <Layout className="ra-map-workspace">
      {isDesktop && (
        <Sider width={240} theme="light" className="ra-workspace-sider ra-workspace-sider-left">
          {chapterPanel}
        </Sider>
      )}

      <Content className="ra-canvas-stage">
        {!isDesktop && (
          <div className="ra-workspace-toolbar">
            <Button
              className="ra-floating-tool"
              icon={<MenuUnfoldOutlined />}
              onClick={() => setChaptersOpen(true)}
            >
              章节
            </Button>
            <Button
              className="ra-floating-tool ra-floating-tool-primary"
              icon={panel === 'qa' ? <MessageOutlined /> : <InfoCircleOutlined />}
              onClick={() => setContextOpen(true)}
            >
              {panel === 'qa' ? 'AI 问答' : '节点详情'}
            </Button>
          </div>
        )}
        <MindMapCanvas
          kbId={id}
          focusNodeId={nodeId}
          onNodeSelect={(node) => selectNode(node.id)}
          onSourceJump={openViewer}
        />
        <div className="ra-canvas-status" aria-label="导图状态">
          <span className="ra-canvas-status-dot" />
          <span>{graph.data?.nodes.length ?? 0} 个节点</span>
          <span className="ra-canvas-status-divider" />
          <span>知识白板</span>
        </div>
      </Content>

      {isDesktop && (
        <Sider width={380} theme="light" className="ra-workspace-sider ra-workspace-sider-right">
          {contextPanel}
        </Sider>
      )}

      <Drawer
        className="ra-workspace-drawer"
        title="课程章节"
        placement="left"
        width="min(86vw, 320px)"
        open={!isDesktop && chaptersOpen}
        onClose={() => setChaptersOpen(false)}
        styles={{ body: { padding: 0 } }}
      >
        {chapterPanel}
      </Drawer>

      <Drawer
        className="ra-workspace-drawer"
        title={panel === 'qa' ? 'AI 图谱问答' : '节点详情'}
        placement="right"
        width="min(92vw, 420px)"
        open={!isDesktop && contextOpen}
        onClose={() => setContextOpen(false)}
        styles={{ body: { padding: 0 } }}
      >
        {contextPanel}
      </Drawer>

      {viewer && (
        <SourceViewer
          docId={viewer.split(':')[0]}
          page={Number(viewer.split(':')[1])}
          bbox={anchor?.bbox ?? null}
          onPageChange={(nextPage) => {
            setAnchor(null);
            patch({ viewer: `${viewer.split(':')[0]}:${nextPage}` });
          }}
          onClose={() => {
            setAnchor(null);
            patch({ viewer: undefined });
          }}
        />
      )}
    </Layout>
  );
}
