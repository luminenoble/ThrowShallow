import {
  ApartmentOutlined,
  BookOutlined,
  BulbOutlined,
  CaretDownOutlined,
  CaretRightOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  PictureOutlined,
  QuestionCircleOutlined,
  ReadOutlined,
} from '@ant-design/icons';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Button, Space, Tag, Typography, theme } from 'antd';
import type { ReactNode } from 'react';

import { NODE_TYPE_COLORS, NODE_TYPE_LABELS, NODE_TYPE_SURFACES } from '@/shared/theme';

import {
  MINDMAP_NODE_HEIGHT,
  MINDMAP_NODE_WIDTH,
  MINDMAP_OVERVIEW_NODE_HEIGHT,
  MINDMAP_OVERVIEW_NODE_WIDTH,
  type MindMapFlowNode,
} from '../adapters';

const { Paragraph, Text } = Typography;

function plainSummary(summaryMd: string): string {
  return summaryMd.replace(/^#{1,6}\s+.*(?:\r?\n|$)/, '').trim();
}

const NODE_TYPE_ICONS: Record<string, ReactNode> = {
  chapter: <BookOutlined />,
  concept: <BulbOutlined />,
  example: <ReadOutlined />,
  exam: <FileTextOutlined />,
  qa: <QuestionCircleOutlined />,
};

function qaCount(meta: Record<string, unknown>): number {
  if (typeof meta.qa_count === 'number' && Number.isFinite(meta.qa_count)) return meta.qa_count;
  return typeof meta.qa_thread_id === 'string' && meta.qa_thread_id.length > 0 ? 1 : 0;
}

/** React Flow 自定义节点：展示类型、标题、摘要与溯源入口。 */
export function MindMapNode({ data, selected, isConnectable, dragging }: NodeProps<MindMapFlowNode>) {
  const { token } = theme.useToken();
  const { mapNode, focused, saving, onSourceJump, hasChildren, collapsed, onToggleChildren } = data;
  const typeColor = NODE_TYPE_COLORS[mapNode.node_type] ?? token.colorPrimary;
  const highlighted = !dragging && (selected || focused);
  const isChapter = mapNode.node_type === 'chapter';
  const isOverview = mapNode.meta.virtual_root === true;
  const branchDirection = data.branchDirection ?? 'RIGHT';
  const targetPosition = branchDirection === 'LEFT' ? Position.Right : Position.Left;
  const sourcePosition = branchDirection === 'LEFT' ? Position.Left : Position.Right;
  const summary = plainSummary(mapNode.summary_md);
  const relatedQaCount = qaCount(mapNode.meta);

  if (isOverview) {
    return (
      <div
        aria-label="知识库总览"
        style={{
          width: MINDMAP_OVERVIEW_NODE_WIDTH,
          height: MINDMAP_OVERVIEW_NODE_HEIGHT,
          display: 'flex',
          alignItems: 'center',
          padding: token.paddingLG,
          color: token.colorTextLightSolid,
          background: token.colorPrimary,
          border: `1px solid ${token.colorPrimaryBorder}`,
          borderRadius: token.borderRadiusLG,
          boxShadow: token.boxShadowSecondary,
          boxSizing: 'border-box',
        }}
      >
        <Handle
          id="source-left"
          type="source"
          position={Position.Left}
          style={{ background: token.colorPrimary, borderColor: token.colorBgContainer }}
        />
        <Space size={token.marginMD} align="center">
          <span
            aria-hidden="true"
            style={{
              width: 44,
              height: 44,
              flex: '0 0 auto',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: token.colorPrimary,
              background: token.colorBgContainer,
              borderRadius: token.borderRadiusLG,
              fontSize: token.fontSizeHeading3,
            }}
          >
            <ApartmentOutlined />
          </span>
          <Space direction="vertical" size={2}>
            <Text
              style={{
                color: token.colorTextLightSolid,
                opacity: 0.78,
                fontSize: token.fontSizeSM,
              }}
            >
              知识库总览
            </Text>
            <Text strong style={{ color: token.colorTextLightSolid, fontSize: token.fontSizeLG }}>
              {mapNode.title}
            </Text>
            <Text
              style={{
                color: token.colorTextLightSolid,
                opacity: 0.82,
                fontSize: token.fontSizeSM,
              }}
            >
              {summary}
            </Text>
          </Space>
        </Space>
        <Handle
          id="source-right"
          type="source"
          position={Position.Right}
          style={{ background: token.colorPrimary, borderColor: token.colorBgContainer }}
        />
      </div>
    );
  }

  return (
    <div
      aria-current={focused ? 'true' : undefined}
      style={{
        width: MINDMAP_NODE_WIDTH,
        height: MINDMAP_NODE_HEIGHT,
        padding: token.paddingSM,
        overflow: 'hidden',
        background: NODE_TYPE_SURFACES[mapNode.node_type] ?? token.colorBgContainer,
        border: `${highlighted ? 2 : 1}px solid ${
          highlighted ? token.colorPrimary : isChapter ? typeColor : token.colorBorderSecondary
        }`,
        borderRadius: token.borderRadiusLG,
        boxShadow: highlighted
          ? token.boxShadowSecondary
          : isChapter
            ? token.boxShadowTertiary
            : 'none',
        boxSizing: 'border-box',
        position: 'relative',
        cursor: isConnectable ? 'move' : 'default',
        transition: dragging ? 'none' : 'border-color 160ms ease, box-shadow 160ms ease',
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
      <Handle
        id="target"
        type="target"
        position={targetPosition}
        isConnectable={isConnectable}
        style={{
          width: 9,
          height: 9,
          background: typeColor,
          borderColor: token.colorBgContainer,
          opacity: isConnectable ? 1 : 0.55,
          cursor: isConnectable ? 'crosshair' : 'default',
        }}
      />

      <Space direction="vertical" size={6} style={{ width: '100%' }}>
        <Space size={4} wrap>
          <Tag color={typeColor} style={{ marginInlineEnd: 0 }}>
            {NODE_TYPE_ICONS[mapNode.node_type]}{' '}
            {NODE_TYPE_LABELS[mapNode.node_type] ?? mapNode.node_type}
          </Tag>
          {hasChildren && (
            <Button
              className="nodrag nopan"
              aria-label={collapsed ? '展开章节' : '折叠章节'}
              icon={collapsed ? <CaretRightOutlined /> : <CaretDownOutlined />}
              size="small"
              type="text"
              style={{ height: 22, paddingInline: 4 }}
              onClick={(event) => {
                event.stopPropagation();
                onToggleChildren?.(mapNode);
              }}
            />
          )}
          {saving && (
            <Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
              保存中…
            </Text>
          )}
        </Space>

        <Text
          strong
          ellipsis={{ tooltip: mapNode.title }}
          style={{ width: '100%', fontSize: isChapter ? token.fontSizeLG : token.fontSize }}
        >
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
          {relatedQaCount > 0 && (
            <Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
              <QuestionCircleOutlined /> 问答 {relatedQaCount}
            </Text>
          )}
        </Space>
      </Space>

      <Handle
        id="source"
        type="source"
        position={sourcePosition}
        isConnectable={isConnectable}
        style={{
          width: 9,
          height: 9,
          background: typeColor,
          borderColor: token.colorBgContainer,
          opacity: isConnectable ? 1 : 0.55,
          cursor: isConnectable ? 'crosshair' : 'default',
        }}
      />
    </div>
  );
}
