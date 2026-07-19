import { FileSearchOutlined, PictureOutlined } from '@ant-design/icons';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Button, Space, Tag, Typography, theme } from 'antd';

import { NODE_TYPE_COLORS, NODE_TYPE_LABELS } from '@/shared/theme';

import { MINDMAP_NODE_HEIGHT, MINDMAP_NODE_WIDTH, type MindMapFlowNode } from '../adapters';

const { Paragraph, Text } = Typography;

function plainSummary(summaryMd: string): string {
  return summaryMd.replace(/^#{1,6}\s+.*(?:\r?\n|$)/, '').trim();
}

/** React Flow 自定义节点：展示类型、标题、摘要与溯源入口。 */
export function MindMapNode({ data, selected }: NodeProps<MindMapFlowNode>) {
  const { token } = theme.useToken();
  const { mapNode, focused, onSourceJump } = data;
  const typeColor = NODE_TYPE_COLORS[mapNode.node_type] ?? token.colorPrimary;
  const highlighted = selected || focused;
  const summary = plainSummary(mapNode.summary_md);

  return (
    <div
      aria-current={focused ? 'true' : undefined}
      style={{
        width: MINDMAP_NODE_WIDTH,
        minHeight: MINDMAP_NODE_HEIGHT,
        padding: token.paddingSM,
        background: token.colorBgContainer,
        border: `${highlighted ? 2 : 1}px solid ${highlighted ? token.colorPrimary : token.colorBorderSecondary}`,
        borderRadius: token.borderRadiusLG,
        boxShadow: highlighted ? token.boxShadowSecondary : token.boxShadowTertiary,
        boxSizing: 'border-box',
        position: 'relative',
      }}
    >
      <span
        aria-hidden="true"
        style={{
          position: 'absolute',
          insetBlock: 4,
          insetInlineStart: 0,
          width: 5,
          background: typeColor,
        }}
      />
      <Handle type="target" position={Position.Left} style={{ background: typeColor }} />

      <Space direction="vertical" size={6} style={{ width: '100%' }}>
        <Space size={4} wrap>
          <Tag color={typeColor} style={{ marginInlineEnd: 0 }}>
            {NODE_TYPE_LABELS[mapNode.node_type] ?? mapNode.node_type}
          </Tag>
          <Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
            v{mapNode.version}
          </Text>
        </Space>

        <Text strong ellipsis={{ tooltip: mapNode.title }} style={{ width: '100%' }}>
          {mapNode.title}
        </Text>

        {summary && (
          <Paragraph
            type="secondary"
            ellipsis={{ rows: 2, tooltip: summary }}
            style={{ marginBottom: 0, fontSize: token.fontSizeSM }}
          >
            {summary}
          </Paragraph>
        )}

        <Space size={token.marginXS} wrap>
          {mapNode.chunk_refs.length > 0 && (
            <Button
              className="nodrag nopan"
              icon={<FileSearchOutlined />}
              size="small"
              type="link"
              style={{ height: 'auto', padding: 0 }}
              onClick={(event) => {
                event.stopPropagation();
                onSourceJump?.(mapNode);
              }}
            >
              溯源 {mapNode.chunk_refs.length}
            </Button>
          )}
          {mapNode.image_refs.length > 0 && (
            <Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
              <PictureOutlined /> {mapNode.image_refs.length}
            </Text>
          )}
        </Space>
      </Space>

      <Handle type="source" position={Position.Right} style={{ background: typeColor }} />
    </div>
  );
}
