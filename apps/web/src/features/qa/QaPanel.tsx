import { useQuery } from '@tanstack/react-query';
import { Button, Input, List, Space, Tag, Typography } from 'antd';
import { Fragment, type ReactNode, useState } from 'react';

import { postSse } from '@/shared/api/sse';
import type { Citation, Paginated, QaMessage, QaThread, SourceAnchor } from '@/shared/api/types';
import { LoadingState } from '@/shared/components';
import { useApiClient } from '@/shared/hooks';

export interface QaPanelProps {
  kbId: string;
  onCitationClick?: (nodeId: string, anchor?: SourceAnchor) => void;
  onAdopted?: (nodeId: string) => void;
}

const CITATION_RE = /\[node:([0-9a-fA-F-]+)\]/g;

function renderContent(
  content: string,
  citations: Citation[],
  onClick?: (nodeId: string, anchor?: SourceAnchor) => void,
) {
  const parts: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  CITATION_RE.lastIndex = 0;
  let i = 0;
  while ((m = CITATION_RE.exec(content))) {
    parts.push(<Fragment key={`t${i}`}>{content.slice(last, m.index)}</Fragment>);
    const nodeId = m[1];
    const anchor = citations.find((c) => c.node_id === nodeId)?.anchors?.[0];
    parts.push(
      <Tag key={`c${i}`} color="purple" style={{ cursor: 'pointer' }} onClick={() => onClick?.(nodeId, anchor)}>
        引用 {i + 1}
      </Tag>,
    );
    last = m.index + m[0].length;
    i += 1;
  }
  parts.push(<Fragment key="tail">{content.slice(last)}</Fragment>);
  return parts;
}

/** QA 面板（M0 占位：线程/消息 + SSE 流式回答 + 引用胶囊 + 采纳）。 */
export function QaPanel({ kbId, onCitationClick, onAdopted }: QaPanelProps) {
  const client = useApiClient();
  const [threadId, setThreadId] = useState<string | undefined>();
  const [question, setQuestion] = useState('');
  const [streaming, setStreaming] = useState('');
  const [busy, setBusy] = useState(false);

  const threads = useQuery({
    queryKey: ['threads', kbId],
    queryFn: () => client.request<Paginated<QaThread>>(`/kbs/${kbId}/qa/threads`),
  });
  const activeThread = threadId ?? threads.data?.items[0]?.id;

  const messages = useQuery({
    queryKey: ['messages', activeThread],
    enabled: Boolean(activeThread),
    queryFn: () => client.request<Paginated<QaMessage>>(`/threads/${activeThread}/messages`),
  });

  const ask = async () => {
    if (!question.trim()) return;
    setBusy(true);
    setStreaming('');
    let acc = '';
    await postSse('/kbs/' + kbId + '/qa/ask', { question, thread_id: activeThread }, client.token, {
      onEvent: (event, data) => {
        if (event === 'delta') {
          acc += (data as { text: string }).text;
          setStreaming(acc);
        }
      },
      onDone: () => {
        setBusy(false);
        setQuestion('');
        setStreaming('');
        void messages.refetch();
        void threads.refetch();
      },
      onError: () => setBusy(false),
    });
  };

  const adopt = async (messageId: string) => {
    const res = await client.request<{ adopted_node_id: string }>(`/qa/messages/${messageId}/adopt`, {
      method: 'POST',
      body: {},
    });
    onAdopted?.(res.adopted_node_id);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minWidth: 320 }}>
      <div style={{ padding: '8px 12px', borderBottom: '1px solid #f0f0f0' }}>
        <Space wrap>
          {threads.data?.items.map((t) => (
            <Tag
              key={t.id}
              color={t.id === activeThread ? 'blue' : undefined}
              style={{ cursor: 'pointer' }}
              onClick={() => setThreadId(t.id)}
            >
              {t.title}
            </Tag>
          ))}
        </Space>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>
        {messages.isLoading ? (
          <LoadingState />
        ) : (
          <List
            dataSource={messages.data?.items ?? []}
            renderItem={(msg) => (
              <List.Item style={{ display: 'block' }}>
                <Typography.Text type={msg.role === 'user' ? 'secondary' : undefined} strong>
                  {msg.role === 'user' ? '我' : 'AI'}
                </Typography.Text>
                <div>{renderContent(msg.content_md, msg.citations, onCitationClick)}</div>
                {msg.role === 'assistant' && (
                  <Button size="small" type="link" onClick={() => adopt(msg.id)}>
                    沉淀到图谱
                  </Button>
                )}
              </List.Item>
            )}
          />
        )}
        {streaming && (
          <div style={{ color: '#1677ff' }}>
            <Typography.Text strong>AI</Typography.Text>
            <div>{streaming}</div>
          </div>
        )}
      </div>

      <div style={{ padding: 12, borderTop: '1px solid #f0f0f0' }}>
        <Space.Compact style={{ width: '100%' }}>
          <Input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onPressEnter={ask}
            placeholder="基于图谱提问…"
            disabled={busy}
          />
          <Button type="primary" loading={busy} onClick={ask}>
            提问
          </Button>
        </Space.Compact>
      </div>
    </div>
  );
}
