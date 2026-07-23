import { describe, expect, it } from 'vitest';

import type { QaThread, SyncEventItem } from '@/shared/api/types';

import { isThreadReadOnly, markQaEventSeen, planQaEvent } from './collaboration';

const thread: QaThread = {
  id: 'thread-1',
  kb_id: 'kb-1',
  title: '原线程',
  created_by: 'owner-1',
};

function event(event_type: string, payload: Record<string, unknown>, actor_id = 'other') {
  return { cursor: 7, kb_id: 'kb-1', event_type, payload, actor_id, created_at: '' } satisfies SyncEventItem;
}

describe('QA 协同事件计划', () => {
  it('他人线程只读，自己的 fork 可写', () => {
    expect(isThreadReadOnly(thread, 'member-2')).toBe(true);
    expect(isThreadReadOnly({ ...thread, created_by: 'member-2' }, 'member-2')).toBe(false);
  });

  it('qa.asked 刷新线程与当前消息，并只提示他人事件', () => {
    const asked = event('qa.asked', { thread_id: 'thread-1', actor_id: 'other' });
    expect(planQaEvent(asked, 'me', 'thread-1')).toEqual({
      refreshThreads: true,
      refreshThreadId: 'thread-1',
      refreshMap: false,
      notification: 'asked',
    });
    expect(planQaEvent({ ...asked, actor_id: 'me' }, 'me', 'thread-1')?.notification).toBeUndefined();
  });

  it('qa.adopted 刷新消息和导图并定位新节点，重复 cursor 被忽略', () => {
    const adopted = event('qa.adopted', {
      thread_id: 'thread-1',
      adopted_node_id: 'node-1',
    });
    expect(planQaEvent(adopted, 'me', 'thread-1')).toMatchObject({
      refreshThreadId: 'thread-1',
      refreshMap: true,
      refreshNodeId: 'node-1',
      focusNodeId: 'node-1',
      notification: 'adopted',
    });
    const seen = new Set<number>();
    expect(markQaEventSeen(adopted, seen)).toBe(true);
    expect(markQaEventSeen(adopted, seen)).toBe(false);
  });
});
