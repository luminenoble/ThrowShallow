// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App as AntdApp, ConfigProvider } from 'antd';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useAuth } from '@/shared/hooks';

import { QaPanel } from './QaPanel';

const ownerThread = {
  id: 'thread-owner',
  kb_id: 'kb-1',
  title: '原线程',
  created_by: 'owner-1',
  created_by_display_name: 'Owner',
};
const forkedThread = {
  ...ownerThread,
  id: 'thread-fork',
  created_by: 'member-2',
  created_by_display_name: 'Member',
  forked_from_thread_id: ownerThread.id,
};
const snapshot = {
  items: [
    {
      id: 'question-1',
      thread_id: ownerThread.id,
      role: 'user',
      content_md: '什么是进程？',
      citations: [],
    },
    {
      id: 'answer-1',
      thread_id: ownerThread.id,
      role: 'assistant',
      content_md: '进程是执行中的程序。',
      citations: [],
    },
  ],
  total: 2,
  page: 1,
  size: 2,
};

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('QaPanel 多人线程', () => {
  beforeEach(() => {
    useAuth.setState({
      token: 'token',
      user: { id: 'member-2', email: 'member@example.com', display_name: 'Member' },
      hydrated: true,
      verified: true,
    });
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockReturnValue({
        matches: false,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }),
    });
    Element.prototype.scrollIntoView = vi.fn();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
  });

  it('他人线程只读，点击 fork 后切换到自己的可写线程', async () => {
    let forked = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/qa/threads/thread-owner/fork') && init?.method === 'POST') {
        forked = true;
        return json(forkedThread, 201);
      }
      if (url.includes('/kbs/kb-1/qa/threads')) {
        const items = forked ? [forkedThread, ownerThread] : [ownerThread];
        return json({ items, total: items.length, page: 1, size: items.length });
      }
      if (url.includes('/threads/thread-fork/messages')) {
        return json({
          ...snapshot,
          items: snapshot.items.map((item) => ({ ...item, thread_id: forkedThread.id })),
        });
      }
      if (url.includes('/threads/thread-owner/messages')) return json(snapshot);
      if (url.includes('/kbs/kb-1/events')) return json({ events: [], cursor: 0 });
      if (url.endsWith('/kbs/kb-1')) {
        return json({ id: 'kb-1', name: '协同库', owner_id: 'owner-1', role: 'editor' });
      }
      throw new Error(`未处理请求：${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ConfigProvider>
          <AntdApp>
            <QaPanel kbId="kb-1" />
          </AntdApp>
        </ConfigProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('这是其他成员的只读对话')).toBeTruthy();
    expect((screen.getByLabelText('问答输入框') as HTMLTextAreaElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: /在此基础上追问/ }));

    await waitFor(() => expect(forked).toBe(true));
    await waitFor(() =>
      expect((screen.getByLabelText('问答输入框') as HTMLTextAreaElement).disabled).toBe(false),
    );
    expect(screen.queryByText('这是其他成员的只读对话')).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/qa/threads/thread-owner/fork',
      expect.objectContaining({ method: 'POST' }),
    );
  });
});
