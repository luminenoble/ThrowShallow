import { Modal, Select, Typography } from 'antd';
import { useEffect, useMemo, useState } from 'react';

import type { MapNode } from '@/shared/api/types';

import { NODE_TYPE_LABELS } from '@/shared/theme';

interface NodeMergeModalProps {
  target?: MapNode;
  nodes: MapNode[];
  open: boolean;
  confirmLoading: boolean;
  onCancel: () => void;
  onConfirm: (source: MapNode) => void;
}

/** 将相近节点合并到当前选中节点；保留当前节点的标题和类型。 */
export function NodeMergeModal({
  target,
  nodes,
  open,
  confirmLoading,
  onCancel,
  onConfirm,
}: NodeMergeModalProps) {
  const [sourceId, setSourceId] = useState<string>();
  const candidates = useMemo(
    () =>
      nodes.filter(
        (node) =>
          node.id !== target?.id &&
          node.node_type === target?.node_type &&
          node.node_type !== 'chapter',
      ),
    [nodes, target?.id, target?.node_type],
  );

  useEffect(() => {
    if (!open) setSourceId(undefined);
  }, [open]);

  const source = candidates.find((node) => node.id === sourceId);

  return (
    <Modal
      open={open}
      title="合并相近节点"
      okText="合并"
      cancelText="取消"
      okButtonProps={{ disabled: !source, danger: true }}
      confirmLoading={confirmLoading}
      onCancel={onCancel}
      onOk={() => source && onConfirm(source)}
      destroyOnHidden
    >
      <Typography.Paragraph>
        将所选节点的资料来源、图片和关联关系迁移到“{target?.title}”，随后删除被合并节点。
      </Typography.Paragraph>
      <Typography.Paragraph type="secondary">
        仅显示同类型的非章节节点，以避免误合并课程结构。
      </Typography.Paragraph>
      <Select
        value={sourceId}
        placeholder={candidates.length ? '选择要合并的节点' : '没有可合并的同类型节点'}
        options={candidates.map((node) => ({
          value: node.id,
          label: `${NODE_TYPE_LABELS[node.node_type] ?? node.node_type} · ${node.title}`,
        }))}
        disabled={!candidates.length}
        style={{ width: '100%' }}
        onChange={setSourceId}
      />
    </Modal>
  );
}
