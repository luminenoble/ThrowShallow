import { useQuery } from '@tanstack/react-query';
import { Layout, Segmented, Space, Typography } from 'antd';
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import type { MapGraph, MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, SourceViewer } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';
import { MindMapCanvas } from '@/features/mindmap/MindMapCanvas';
import { QaPanel } from '@/features/qa/QaPanel';

const { Sider, Content } = Layout;

function NodeDetail({
  kbId,
  nodeId,
  onSourceJump,
}: {
  kbId: string;
  nodeId?: string;
  onSourceJump: (a: SourceAnchor) => void;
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
  const node: MapNode | undefined = graph.data?.nodes.find((n) => n.id === nodeId);

  if (!nodeId || !node) return <EmptyState description="点击左侧或画布节点查看详情" />;
  return (
    <div style={{ padding: 12 }}>
      <Typography.Title level={5}>{node.title}</Typography.Title>
      <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>{node.summary_md}</Typography.Paragraph>
      <Typography.Text type="secondary">溯源</Typography.Text>
      <div>
        {(sources.data?.anchors ?? []).map((a, i) => (
          <a key={i} style={{ display: 'block' }} onClick={() => onSourceJump(a)}>
            第 {a.page_no} 页{a.quote ? ` · ${a.quote}` : ''} ↧
          </a>
        ))}
      </div>
    </div>
  );
}

export function MapWorkspace() {
  const { id = '' } = useParams();
  const client = useApiClient();
  const [sp, setSp] = useSearchParams();
  const nodeId = sp.get('node') ?? undefined;
  const panel = sp.get('panel') ?? 'detail';
  const viewer = sp.get('viewer');
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);

  const patch = (kv: Record<string, string | undefined>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(kv)) {
      if (v === undefined) next.delete(k);
      else next.set(k, v);
    }
    setSp(next);
  };

  const openViewer = (a: SourceAnchor) => {
    setAnchor(a);
    patch({ viewer: `${a.doc_id}:${a.page_no}` });
  };

  const chapters = useQuery({
    queryKey: ['map', id],
    queryFn: () => client.request<MapGraph>(`/kbs/${id}/map`),
  });
  const chapterNodes = chapters.data?.nodes.filter((n) => n.node_type === 'chapter') ?? [];

  return (
    <Layout style={{ height: 'calc(100vh - 64px)' }}>
      <Sider width={220} theme="light" style={{ overflow: 'auto', borderRight: '1px solid #f0f0f0' }}>
        <div style={{ padding: 12 }}>
          <Typography.Text strong>章节</Typography.Text>
          <div style={{ marginTop: 8 }}>
            {chapterNodes.map((c) => (
              <a
                key={c.id}
                style={{ display: 'block', padding: '4px 0', fontWeight: c.id === nodeId ? 600 : 400 }}
                onClick={() => patch({ node: c.id, panel: 'detail' })}
              >
                {c.title}
              </a>
            ))}
          </div>
        </div>
      </Sider>

      <Content style={{ overflow: 'hidden' }}>
        <MindMapCanvas
          kbId={id}
          focusNodeId={nodeId}
          onNodeSelect={(n) => patch({ node: n.id, panel: 'detail' })}
          onSourceJump={openViewer}
        />
      </Content>

      <Sider width={380} theme="light" style={{ overflow: 'auto', borderLeft: '1px solid #f0f0f0' }}>
        <div style={{ padding: 12, borderBottom: '1px solid #f0f0f0' }}>
          <Space>
            <Segmented
              value={panel}
              onChange={(v) => patch({ panel: String(v) })}
              options={[
                { label: '节点详情', value: 'detail' },
                { label: '问答', value: 'qa' },
              ]}
            />
          </Space>
        </div>
        {panel === 'qa' ? (
          <QaPanel
            kbId={id}
            onCitationClick={(nid, a) => {
              patch({ node: nid, panel: 'detail' });
              if (a) openViewer(a);
            }}
            onAdopted={(nid) => patch({ node: nid })}
          />
        ) : (
          <NodeDetail kbId={id} nodeId={nodeId} onSourceJump={openViewer} />
        )}
      </Sider>

      {viewer && (
        <SourceViewer
          docId={viewer.split(':')[0]}
          page={Number(viewer.split(':')[1])}
          bbox={anchor?.bbox ?? null}
          onClose={() => patch({ viewer: undefined })}
        />
      )}
    </Layout>
  );
}
