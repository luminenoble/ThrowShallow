import { useQuery } from '@tanstack/react-query';
import { Card, Space, Tag } from 'antd';

import type { MapGraph, MapNode, SourceAnchor } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';
import { NODE_TYPE_COLORS, NODE_TYPE_LABELS } from '@/shared/theme';

export interface MindMapCanvasProps {
  kbId: string;
  onNodeSelect?: (node: MapNode) => void;
  onSourceJump?: (anchor: SourceAnchor) => void;
  focusNodeId?: string;
}

/**
 * MAP 画布（M0 占位：静态渲染 fixtures 30 节点，按 node_type 分列）。
 * 正式版由 MAP owner 用 @xyflow/react + elkjs 交付，props 契约保持不变。
 */
export function MindMapCanvas({ kbId, onNodeSelect, onSourceJump, focusNodeId }: MindMapCanvasProps) {
  const client = useApiClient();
  const { data, isLoading } = useQuery({
    queryKey: ['map', kbId],
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });

  if (isLoading) return <LoadingState tip="加载导图…" />;
  if (!data || data.nodes.length === 0) return <EmptyState description="该库还没有导图，去资料页上传后重建" />;

  const jumpSource = async (node: MapNode) => {
    const res = await client.request<{ anchors: SourceAnchor[] }>(`/map/nodes/${node.id}/sources`);
    if (res.anchors[0]) onSourceJump?.(res.anchors[0]);
  };

  const byType = data.nodes.reduce<Record<string, MapNode[]>>((acc, n) => {
    (acc[n.node_type] ??= []).push(n);
    return acc;
  }, {});

  return (
    <div style={{ display: 'flex', gap: 12, overflowX: 'auto', padding: 16, height: '100%' }}>
      {Object.entries(byType).map(([type, nodes]) => (
        <div key={type} style={{ minWidth: 220 }}>
          <Tag color={NODE_TYPE_COLORS[type]} style={{ marginBottom: 8 }}>
            {NODE_TYPE_LABELS[type] ?? type} · {nodes.length}
          </Tag>
          <Space direction="vertical" style={{ width: '100%' }}>
            {nodes.map((node) => (
              <Card
                key={node.id}
                size="small"
                hoverable
                onClick={() => onNodeSelect?.(node)}
                style={{
                  borderLeft: `4px solid ${NODE_TYPE_COLORS[node.node_type]}`,
                  outline: node.id === focusNodeId ? '2px solid #1677ff' : 'none',
                }}
              >
                <div style={{ fontWeight: 500 }}>{node.title}</div>
                {node.chunk_refs.length > 0 && (
                  <a
                    onClick={(e) => {
                      e.stopPropagation();
                      void jumpSource(node);
                    }}
                  >
                    ↧ 溯源（{node.chunk_refs.length}）
                  </a>
                )}
              </Card>
            ))}
          </Space>
        </div>
      ))}
    </div>
  );
}
