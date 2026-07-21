import { Alert, Input, Modal, Space, Typography } from 'antd';
import { useEffect, useState } from 'react';

import type { QaMessage } from '@/shared/api/types';

interface AdoptDialogProps {
  open: boolean;
  message?: QaMessage;
  loading?: boolean;
  error?: string;
  onCancel: () => void;
  onConfirm: (parentNodeId?: string) => void;
}

export function AdoptDialog({
  open,
  message,
  loading,
  error,
  onCancel,
  onConfirm,
}: AdoptDialogProps) {
  const [parentNodeId, setParentNodeId] = useState('');

  useEffect(() => {
    if (open) setParentNodeId('');
  }, [open, message?.id]);

  return (
    <Modal
      open={open}
      title="沉淀回答到图谱"
      okText="确认沉淀"
      cancelText="取消"
      confirmLoading={loading}
      onCancel={onCancel}
      onOk={() => onConfirm(parentNodeId.trim() || undefined)}
    >
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <div className="qa-adopt-preview">
          <Typography.Text type="secondary">回答预览</Typography.Text>
          <Typography.Paragraph ellipsis={{ rows: 6 }}>
            {message?.content_md || '暂无回答内容'}
          </Typography.Paragraph>
        </div>
        <div>
          <Typography.Text strong>挂载节点 ID（可选）</Typography.Text>
          <Input
            value={parentNodeId}
            placeholder="留空时自动选择引用最多的节点"
            onChange={(event) => setParentNodeId(event.target.value)}
          />
        </div>
        <Typography.Text type="secondary">
          本阶段会预览回答并调用现有 adopt 接口；标题、摘要和关系编辑将在图谱沉淀阶段完善。
        </Typography.Text>
        {error && <Alert type="error" showIcon message={error} />}
      </Space>
    </Modal>
  );
}
