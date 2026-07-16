import { useQuery } from '@tanstack/react-query';
import { Card, List, Space, Tag, Typography } from 'antd';
import { useState } from 'react';

import type { Chunk, DocumentMeta, Paginated, SourceAnchor } from '@/shared/api/types';
import { EmptyState, LoadingState } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';

export interface DocumentsPanelProps {
  kbId: string;
  onSourceJump?: (anchor: SourceAnchor) => void;
}

/** 资料页（M0 占位）：文档列表 + 选中文档的可读卡片流，卡片来源可回跳。 */
export function DocumentsPanel({ kbId, onSourceJump }: DocumentsPanelProps) {
  const client = useApiClient();
  const [docId, setDocId] = useState<string | undefined>();

  const docs = useQuery({
    queryKey: ['documents', kbId],
    queryFn: () => client.request<Paginated<DocumentMeta>>(`/kbs/${kbId}/documents`),
  });
  const activeDoc = docId ?? docs.data?.items[0]?.id;

  const chunks = useQuery({
    queryKey: ['chunks', activeDoc],
    enabled: Boolean(activeDoc),
    queryFn: () => client.request<Paginated<Chunk>>(`/documents/${activeDoc}/chunks`),
  });

  if (docs.isLoading) return <LoadingState />;
  if (!docs.data || docs.data.items.length === 0)
    return <EmptyState description="还没有资料，上传讲义后自动生成可读卡片" />;

  return (
    <div style={{ display: 'flex', gap: 16, padding: 16, height: '100%' }}>
      <div style={{ width: 240 }}>
        <List
          header={<Typography.Text strong>文档</Typography.Text>}
          bordered
          dataSource={docs.data.items}
          renderItem={(d) => (
            <List.Item
              onClick={() => setDocId(d.id)}
              style={{ cursor: 'pointer', background: d.id === activeDoc ? '#e6f4ff' : undefined }}
            >
              <Space direction="vertical" size={0}>
                <span>{d.filename}</span>
                <Tag>{d.status}</Tag>
              </Space>
            </List.Item>
          )}
        />
      </div>
      <div style={{ flex: 1, overflowY: 'auto' }}>
        {chunks.isLoading ? (
          <LoadingState />
        ) : (
          <Space direction="vertical" style={{ width: '100%' }}>
            {chunks.data?.items.map((c) => (
              <Card key={c.id} size="small" title={c.summary}>
                <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>{c.readable_md}</Typography.Paragraph>
                <Space wrap>
                  {c.anchors.map((a, idx) => (
                    <a key={idx} onClick={() => onSourceJump?.(a)}>
                      第 {a.page_no} 页 ↧
                    </a>
                  ))}
                </Space>
              </Card>
            ))}
          </Space>
        )}
      </div>
    </div>
  );
}
