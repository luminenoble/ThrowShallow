import { Form, Input, Modal, Select, Typography } from 'antd';
import { useEffect } from 'react';

import type { MapNode } from '@/shared/api/types';
import { NODE_TYPE_LABELS } from '@/shared/theme';

import type { MapNodeDraft } from './hooks/useMapData';

const NODE_TYPE_OPTIONS = ['chapter', 'concept', 'example', 'exam', 'qa'].map((value) => ({
  value,
  label: NODE_TYPE_LABELS[value],
}));

interface NodeEditorModalProps {
  mode: 'create' | 'edit' | null;
  node?: MapNode;
  parentTitle?: string;
  confirmLoading: boolean;
  onCancel: () => void;
  onSubmit: (draft: MapNodeDraft) => void;
}

/** 画布内节点编辑表单；不承担右侧节点详情栏职责。 */
export function NodeEditorModal({
  mode,
  node,
  parentTitle,
  confirmLoading,
  onCancel,
  onSubmit,
}: NodeEditorModalProps) {
  const [form] = Form.useForm<MapNodeDraft>();

  useEffect(() => {
    if (!mode) return;
    form.setFieldsValue(
      mode === 'edit' && node
        ? {
            title: node.title,
            summary_md: node.summary_md,
            node_type: node.node_type,
          }
        : { title: '', summary_md: '', node_type: 'concept' },
    );
  }, [form, mode, node]);

  return (
    <Modal
      open={mode !== null}
      title={mode === 'create' ? '新增子节点' : '编辑节点'}
      okText={mode === 'create' ? '创建' : '保存'}
      cancelText="取消"
      confirmLoading={confirmLoading}
      onCancel={onCancel}
      onOk={() => form.submit()}
      afterClose={() => form.resetFields()}
      destroyOnHidden
    >
      {mode === 'create' && parentTitle && (
        <Typography.Paragraph type="secondary">
          新节点将挂在“{parentTitle}”下方，关系为“包含”。
        </Typography.Paragraph>
      )}
      <Form<MapNodeDraft> form={form} layout="vertical" onFinish={onSubmit}>
        <Form.Item
          name="title"
          label="节点标题"
          rules={[
            { required: true, whitespace: true, message: '请输入节点标题' },
            { max: 80, message: '节点标题不能超过 80 个字符' },
          ]}
        >
          <Input placeholder="例如：进程的状态转换" maxLength={80} showCount />
        </Form.Item>
        <Form.Item
          name="node_type"
          label="节点类型"
          rules={[{ required: true, message: '请选择节点类型' }]}
        >
          <Select options={NODE_TYPE_OPTIONS} />
        </Form.Item>
        <Form.Item
          name="summary_md"
          label="内容摘要"
          rules={[{ max: 1000, message: '内容摘要不能超过 1000 个字符' }]}
        >
          <Input.TextArea
            placeholder="用简短文字说明这个知识点，也可以填写 Markdown"
            autoSize={{ minRows: 4, maxRows: 8 }}
            maxLength={1000}
            showCount
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
