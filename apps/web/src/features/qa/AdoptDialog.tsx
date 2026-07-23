import { Alert, Input, Modal, Select, Space, Typography } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

import type { MapGraph, QaMessage } from '@/shared/api/types';
import { useApiClient } from '@/shared/hooks';

export interface AdoptValues {
  title: string;
  summaryMd: string;
  parentNodeId?: string;
}

interface AdoptDialogProps {
  open: boolean;
  kbId: string;
  message?: QaMessage;
  question?: QaMessage;
  loading?: boolean;
  error?: string;
  onCancel: () => void;
  onConfirm: (values: AdoptValues) => void;
}

function suggestedTitle(questionContent?: string): string {
  const content = questionContent?.trim() || '问答节点';
  return content.length > 80 ? `${content.slice(0, 80)}…` : content;
}

export function AdoptDialog({
  open,
  kbId,
  message,
  question,
  loading,
  error,
  onCancel,
  onConfirm,
}: AdoptDialogProps) {
  const client = useApiClient();
  const [title, setTitle] = useState('');
  const [summaryMd, setSummaryMd] = useState('');
  const [parentNodeId, setParentNodeId] = useState<string>();
  const questionContent = question?.content_md;
  const messageContent = message?.content_md;
  const suggestedParentNodeId = message?.citations[0]?.node_id;
  const graph = useQuery({
    queryKey: ['map', kbId],
    enabled: open,
    queryFn: () => client.request<MapGraph>(`/kbs/${kbId}/map`),
  });

  useEffect(() => {
    if (!open) return;
    setTitle(suggestedTitle(questionContent));
    setSummaryMd(messageContent?.trim() || '');
    setParentNodeId(suggestedParentNodeId);
  }, [messageContent, open, questionContent, suggestedParentNodeId]);

  const parentOptions = useMemo(
    () =>
      (graph.data?.nodes ?? [])
        .filter((node) => node.node_type !== 'qa')
        .map((node) => ({ value: node.id, label: node.title })),
    [graph.data?.nodes],
  );

  return (
    <Modal
      open={open}
      title="沉淀回答到图谱"
      okText="确认沉淀"
      cancelText="取消"
      confirmLoading={loading}
      okButtonProps={{ disabled: !title.trim() || !summaryMd.trim() }}
      onCancel={onCancel}
      onOk={() =>
        onConfirm({
          title: title.trim(),
          summaryMd: summaryMd.trim(),
          parentNodeId,
        })
      }
    >
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <div>
          <Typography.Text strong>节点标题</Typography.Text>
          <Input
            value={title}
            maxLength={200}
            showCount
            placeholder="输入问答节点标题"
            onChange={(event) => setTitle(event.target.value)}
          />
        </div>
        <div>
          <Typography.Text strong>节点摘要</Typography.Text>
          <Input.TextArea
            value={summaryMd}
            autoSize={{ minRows: 4, maxRows: 9 }}
            placeholder="编辑沉淀到图谱的回答摘要"
            onChange={(event) => setSummaryMd(event.target.value)}
          />
        </div>
        <div>
          <Typography.Text strong>挂载位置</Typography.Text>
          <Select
            allowClear
            showSearch
            value={parentNodeId}
            loading={graph.isLoading}
            options={parentOptions}
            optionFilterProp="label"
            placeholder="留空时自动选择首个引用或章节节点"
            status={graph.error ? 'error' : undefined}
            onChange={setParentNodeId}
          />
        </div>
        <Typography.Text type="secondary">
          系统将创建 QA 节点，并以 derived_from 关系连接到挂载节点。
        </Typography.Text>
        {error && <Alert type="error" showIcon message={error} />}
      </Space>
    </Modal>
  );
}
