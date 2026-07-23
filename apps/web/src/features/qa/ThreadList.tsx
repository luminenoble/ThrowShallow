import { MessageOutlined, PlusOutlined } from '@ant-design/icons';
import { Button, Empty, Skeleton, Tooltip } from 'antd';

import type { QaThread } from '@/shared/api/types';

interface ThreadListProps {
  threads: QaThread[];
  activeThreadId?: string;
  newConversation: boolean;
  loading?: boolean;
  onSelect: (threadId: string) => void;
  onNew: () => void;
}

export function ThreadList({
  threads,
  activeThreadId,
  newConversation,
  loading,
  onSelect,
  onNew,
}: ThreadListProps) {
  return (
    <aside className="qa-thread-list" aria-label="问答线程">
      <div className="qa-thread-list-header">
        <span>对话</span>
        <Tooltip title="新建对话">
          <Button
            type="text"
            size="small"
            icon={<PlusOutlined />}
            aria-label="新建对话"
            onClick={onNew}
          />
        </Tooltip>
      </div>

      <div className="qa-thread-items">
        <button
          type="button"
          className={`qa-thread-item ${newConversation ? 'is-active' : ''}`}
          onClick={onNew}
        >
          <PlusOutlined />
          <span>新对话</span>
        </button>

        {loading ? (
          <Skeleton active paragraph={{ rows: 3 }} title={false} />
        ) : threads.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无历史对话" />
        ) : (
          threads.map((thread) => (
            <button
              type="button"
              key={thread.id}
              className={`qa-thread-item ${!newConversation && thread.id === activeThreadId ? 'is-active' : ''}`}
              onClick={() => onSelect(thread.id)}
              title={thread.title}
            >
              <MessageOutlined />
              <span className="qa-thread-copy">
                <span>{thread.title}</span>
                <small>{thread.created_by_display_name ?? '知识库成员'}</small>
              </span>
            </button>
          ))
        )}
      </div>
    </aside>
  );
}
