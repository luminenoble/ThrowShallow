import { FileSearchOutlined, LinkOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { Button, Popover, Skeleton, Typography } from 'antd';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import type { Citation, MapNode, SourceAnchor } from '@/shared/api/types';
import { useApiClient } from '@/shared/hooks';

import { parseCitationSegments } from './citationSegments';

interface CitationChipProps {
  citation: Citation;
  index: number;
  onCitationClick?: (nodeId: string, anchor?: SourceAnchor) => void;
}

export function CitationChip({ citation, index, onCitationClick }: CitationChipProps) {
  const client = useApiClient();
  const node = useQuery({
    queryKey: ['map-node', citation.node_id],
    queryFn: () => client.request<MapNode>(`/map/nodes/${citation.node_id}`),
    staleTime: 5 * 60_000,
    gcTime: 15 * 60_000,
  });
  const anchor = citation.anchors[0];

  const preview = (
    <div className="qa-citation-preview">
      {node.isLoading ? (
        <Skeleton active paragraph={{ rows: 2 }} title={{ width: '70%' }} />
      ) : (
        <>
          <Typography.Text strong>{node.data?.title ?? `节点 ${index}`}</Typography.Text>
          <Typography.Paragraph type="secondary" ellipsis={{ rows: 4 }}>
            {node.data?.summary_md || anchor?.quote || '暂无节点摘要'}
          </Typography.Paragraph>
          {anchor && (
            <Button
              type="link"
              size="small"
              icon={<FileSearchOutlined />}
              onClick={() => onCitationClick?.(citation.node_id, anchor)}
            >
              查看原文（第 {anchor.page_no} 页）
            </Button>
          )}
          {!anchor && (
            <Typography.Text type="secondary" className="qa-ai-source-label">
              AI 生成，无原文出处
            </Typography.Text>
          )}
        </>
      )}
    </div>
  );

  return (
    <Popover content={preview} trigger={['hover', 'focus']} placement="top">
      <button
        type="button"
        className="qa-citation-chip"
        aria-label={`引用 ${index}${node.data?.title ? `：${node.data.title}` : ''}`}
        onClick={() => onCitationClick?.(citation.node_id)}
      >
        <LinkOutlined />
        <span>{node.data?.title ?? `引用 ${index}`}</span>
        <sup>{index}</sup>
      </button>
    </Popover>
  );
}

export function CitationText({
  content,
  citations,
  onCitationClick,
}: {
  content: string;
  citations: Citation[];
  onCitationClick?: (nodeId: string, anchor?: SourceAnchor) => void;
}) {
  const segments = parseCitationSegments(content, citations);
  const citationByIndex = new Map<number, Citation>();
  const markdown = segments
    .map((segment) => {
      if (segment.type === 'text') return segment.value;
      citationByIndex.set(segment.index, segment.citation);
      return `[引用 ${segment.index}](#qa-citation-${segment.index})`;
    })
    .join('');

  return (
    <div className="qa-message-content">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        components={{
          a: ({ href, children }) => {
            const match = /^#qa-citation-(\d+)$/.exec(href ?? '');
            if (match) {
              const index = Number(match[1]);
              const citation = citationByIndex.get(index);
              return citation ? (
                <CitationChip
                  citation={citation}
                  index={index}
                  onCitationClick={onCitationClick}
                />
              ) : null;
            }
            return (
              <a href={href} target="_blank" rel="noreferrer noopener">
                {children}
              </a>
            );
          },
        }}
      >
        {markdown}
      </ReactMarkdown>
    </div>
  );
}
