import {
  CheckCircleOutlined,
  MessageOutlined,
  ReloadOutlined,
  SendOutlined,
} from '@ant-design/icons';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, App as AntdApp, Button, Empty, Input, Space, Spin, Tag, Typography } from 'antd';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { Paginated, QaMessage, QaThread, SourceAnchor } from '@/shared/api/types';
import { useApiClient, useAuth } from '@/shared/hooks';

import { AdoptDialog } from './AdoptDialog';
import type { AdoptValues } from './AdoptDialog';
import { CitationText } from './CitationChip';
import { ThreadList } from './ThreadList';
import { useAskStream } from './hooks/useAskStream';
import { questionForAnswer, shouldShowPendingQuestion, type PendingQuestion } from './messageOrder';
import './QaPanel.css';

export interface QaPanelProps {
  kbId: string;
  onCitationClick?: (nodeId: string, anchor?: SourceAnchor) => void;
  onAdopted?: (nodeId: string) => void;
}

function readableError(error: unknown, fallback = '请求失败，请稍后重试'): string {
  return error instanceof Error ? error.message : fallback;
}

export function QaPanel({ kbId, onCitationClick, onAdopted }: QaPanelProps) {
  const client = useApiClient();
  const currentUser = useAuth((state) => state.user);
  const queryClient = useQueryClient();
  const { message: messageApi } = AntdApp.useApp();
  const [activeThreadId, setActiveThreadId] = useState<string>();
  const [newConversation, setNewConversation] = useState(false);
  const [question, setQuestion] = useState('');
  const [pendingQuestion, setPendingQuestion] = useState<PendingQuestion>();
  const [adoptMessage, setAdoptMessage] = useState<QaMessage>();
  const messageEndRef = useRef<HTMLDivElement>(null);

  const threads = useQuery({
    queryKey: ['threads', kbId],
    queryFn: () => client.request<Paginated<QaThread>>(`/kbs/${kbId}/qa/threads`),
  });
  const threadItems = threads.data?.items ?? [];
  const displayNewConversation =
    newConversation || (!threads.isLoading && threadItems.length === 0);
  const effectiveThreadId = displayNewConversation
    ? undefined
    : (activeThreadId ?? threadItems[0]?.id);
  const activeThread = threadItems.find((thread) => thread.id === effectiveThreadId);
  const threadReadOnly = Boolean(
    activeThread && currentUser && activeThread.created_by !== currentUser.id,
  );

  const messages = useQuery({
    queryKey: ['messages', effectiveThreadId ?? 'new'],
    enabled: Boolean(effectiveThreadId),
    queryFn: () => client.request<Paginated<QaMessage>>(`/threads/${effectiveThreadId!}/messages`),
  });
  const messageItems = messages.data?.items ?? [];
  const showPendingQuestion = shouldShowPendingQuestion(pendingQuestion, messageItems);

  const handleStreamComplete = useCallback(
    ({ threadId }: { threadId?: string }) => {
      if (threadId) {
        setActiveThreadId(threadId);
        setNewConversation(false);
        void queryClient.invalidateQueries({ queryKey: ['messages', threadId] });
      }
      void queryClient.invalidateQueries({ queryKey: ['threads', kbId] });
    },
    [kbId, queryClient],
  );

  const stream = useAskStream({
    kbId,
    token: client.token,
    onComplete: handleStreamComplete,
  });

  const adopt = useMutation({
    mutationFn: ({ messageId, values }: { messageId: string; values: AdoptValues }) =>
      client.request<{ adopted_node_id: string }>(`/qa/messages/${messageId}/adopt`, {
        method: 'POST',
        body: {
          parent_node_id: values.parentNodeId,
          title: values.title,
          summary_md: values.summaryMd,
        },
      }),
    onSuccess: async (result) => {
      messageApi.success('回答已沉淀到图谱');
      setAdoptMessage(undefined);
      adopt.reset();
      await Promise.all([
        effectiveThreadId
          ? queryClient.invalidateQueries({ queryKey: ['messages', effectiveThreadId] })
          : Promise.resolve(),
        queryClient.invalidateQueries({ queryKey: ['map', kbId] }),
        queryClient.invalidateQueries({ queryKey: ['map-node', result.adopted_node_id] }),
      ]);
      onAdopted?.(result.adopted_node_id);
    },
  });

  const persistedStream = useMemo(
    () => messages.data?.items.some((item) => item.id === stream.messageId) ?? false,
    [messages.data?.items, stream.messageId],
  );
  const showStreamMessage = Boolean(stream.content) && !persistedStream;
  const adoptQuestion = adoptMessage ? questionForAnswer(messageItems, adoptMessage.id) : undefined;

  useEffect(() => {
    messageEndRef.current?.scrollIntoView({ block: 'end' });
  }, [messages.data?.items.length, stream.content]);

  const selectThread = (threadId: string) => {
    stream.reset();
    setPendingQuestion(undefined);
    setNewConversation(false);
    setActiveThreadId(threadId);
  };

  const startNewConversation = () => {
    stream.reset();
    setPendingQuestion(undefined);
    setActiveThreadId(undefined);
    setNewConversation(true);
    setQuestion('');
  };

  const submitQuestion = async () => {
    const value = question.trim();
    if (!value || stream.busy || threadReadOnly) return;
    setQuestion('');
    setPendingQuestion({ content: value, initialMessageCount: messageItems.length });
    await stream.ask({ question: value, threadId: effectiveThreadId });
  };

  const chatTitle = displayNewConversation ? '新对话' : (activeThread?.title ?? 'AI 图谱问答');

  return (
    <section className="qa-panel" aria-label="AI 图谱问答">
      <div className="qa-panel-shell">
        <ThreadList
          threads={threadItems}
          activeThreadId={effectiveThreadId}
          newConversation={displayNewConversation}
          loading={threads.isLoading}
          onSelect={selectThread}
          onNew={startNewConversation}
        />

        <div className="qa-chat">
          <header className="qa-chat-header">
            <div>
              <span className="ra-panel-eyebrow">GROUNDED QA</span>
              <Typography.Text strong>{chatTitle}</Typography.Text>
            </div>
            <Tag color={stream.busy ? 'processing' : 'default'}>
              {stream.busy ? '生成中' : '基于知识图谱'}
            </Tag>
          </header>

          {threads.error && (
            <Alert
              type="error"
              showIcon
              message="对话列表加载失败"
              description={readableError(threads.error)}
              action={<Button onClick={() => void threads.refetch()}>重试</Button>}
            />
          )}

          <div className="qa-message-list" aria-live="polite">
            {messages.isLoading ? (
              <div className="qa-centered-state">
                <Spin tip="正在加载对话" />
              </div>
            ) : messages.error ? (
              <Alert
                type="error"
                showIcon
                message="消息加载失败"
                description={readableError(messages.error)}
                action={<Button onClick={() => void messages.refetch()}>重试</Button>}
              />
            ) : messageItems.length === 0 && !showStreamMessage && !showPendingQuestion ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="提出一个问题，回答会引用可回跳的图谱节点"
              />
            ) : (
              messageItems.map((item) => (
                <article key={item.id} className={`qa-message qa-message-${item.role}`}>
                  <div className="qa-message-author">
                    {item.role === 'user' ? '我' : 'AI'}
                    {item.adopted_node_id && (
                      <Tag color="success" icon={<CheckCircleOutlined />}>
                        已沉淀
                      </Tag>
                    )}
                  </div>
                  <CitationText
                    content={item.content_md}
                    citations={item.citations}
                    onCitationClick={onCitationClick}
                  />
                  {item.role === 'assistant' && !item.adopted_node_id && item.content_md && (
                    <Button
                      className="qa-adopt-button"
                      size="small"
                      type="text"
                      icon={<MessageOutlined />}
                      onClick={() => {
                        adopt.reset();
                        setAdoptMessage(item);
                      }}
                    >
                      沉淀到图谱
                    </Button>
                  )}
                </article>
              ))
            )}

            {showPendingQuestion && pendingQuestion && (
              <article className="qa-message qa-message-user qa-message-pending">
                <div className="qa-message-author">我</div>
                <div className="qa-message-content">{pendingQuestion.content}</div>
              </article>
            )}

            {showStreamMessage && (
              <article className="qa-message qa-message-assistant qa-message-streaming">
                <div className="qa-message-author">
                  AI
                  {stream.busy && <span className="qa-stream-pulse" aria-label="正在生成" />}
                </div>
                <CitationText
                  content={stream.content}
                  citations={stream.citations}
                  onCitationClick={onCitationClick}
                />
              </article>
            )}

            {stream.status === 'error' && (
              <Alert
                type="warning"
                showIcon
                message="回答中断"
                description={stream.error}
                action={
                  <Space>
                    <Button
                      size="small"
                      icon={<ReloadOutlined />}
                      onClick={() => void stream.retry()}
                    >
                      重试
                    </Button>
                    <Button size="small" type="text" onClick={stream.reset}>
                      关闭
                    </Button>
                  </Space>
                }
              />
            )}
            <div ref={messageEndRef} />
          </div>

          <footer className="qa-composer">
            {threadReadOnly && (
              <Alert
                type="info"
                showIcon
                message="这是其他成员的只读对话"
                action={<Button onClick={startNewConversation}>新建我的对话</Button>}
              />
            )}
            <div className="qa-composer-row">
              <Input.TextArea
                value={question}
                maxLength={4000}
                autoSize={{ minRows: 1, maxRows: 5 }}
                placeholder={
                  threadReadOnly ? '请新建自己的对话后追问' : '基于图谱提问，Shift + Enter 换行'
                }
                disabled={stream.busy || threadReadOnly}
                onChange={(event) => setQuestion(event.target.value)}
                onPressEnter={(event) => {
                  if (!event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void submitQuestion();
                  }
                }}
              />
              <Button
                type="primary"
                icon={<SendOutlined />}
                loading={stream.busy}
                disabled={!question.trim() || threadReadOnly}
                onClick={() => void submitQuestion()}
              >
                提问
              </Button>
            </div>
            <Typography.Text type="secondary" className="qa-composer-hint">
              回答仅依据当前知识库资料，并在论断后标注可验证引用。
            </Typography.Text>
          </footer>
        </div>
      </div>

      <AdoptDialog
        open={Boolean(adoptMessage)}
        kbId={kbId}
        message={adoptMessage}
        question={adoptQuestion}
        loading={adopt.isPending}
        error={adopt.error ? readableError(adopt.error) : undefined}
        onCancel={() => {
          setAdoptMessage(undefined);
          adopt.reset();
        }}
        onConfirm={(values) => {
          if (adoptMessage) adopt.mutate({ messageId: adoptMessage.id, values });
        }}
      />
    </section>
  );
}
