import { describe, expect, it } from 'vitest';

import type { AskStreamState } from './useAskStream';
import { reduceAskStreamEvent } from './useAskStream';

const initial: AskStreamState = {
  status: 'streaming',
  content: '',
  citations: [],
};

describe('reduceAskStreamEvent', () => {
  it('按 meta、delta、citations、done 顺序累计状态', () => {
    let state = reduceAskStreamEvent(initial, 'meta', {
      thread_id: 'thread-1',
      message_id: 'message-1',
    });
    state = reduceAskStreamEvent(state, 'delta', { text: '上下文' });
    state = reduceAskStreamEvent(state, 'delta', { text: '切换' });
    state = reduceAskStreamEvent(state, 'citations', {
      citations: [{ node_id: 'node-1', anchors: [] }],
    });
    state = reduceAskStreamEvent(state, 'done', { message_id: 'message-1' });

    expect(state).toMatchObject({
      threadId: 'thread-1',
      messageId: 'message-1',
      content: '上下文切换',
      citations: [{ node_id: 'node-1', anchors: [] }],
    });
  });

  it('忽略未知事件', () => {
    expect(reduceAskStreamEvent(initial, 'heartbeat', {})).toBe(initial);
  });

  it('断线恢复先保留残片，收到持久化回放 reset 后替换为权威内容', () => {
    const interrupted: AskStreamState = {
      ...initial,
      status: 'error',
      content: '已接收残片',
      requestId: 'request-1',
    };
    let state = reduceAskStreamEvent(interrupted, 'meta', {
      request_id: 'request-1',
      recovered: true,
      question_message_id: 'question-1',
      answer_message_id: 'answer-1',
      message_id: 'answer-1',
    });
    expect(state.content).toBe('已接收残片');
    state = reduceAskStreamEvent(state, 'reset', { reason: 'persisted_replay' });
    state = reduceAskStreamEvent(state, 'delta', { text: '完整回答' });
    expect(state).toMatchObject({
      content: '完整回答',
      requestId: 'request-1',
      questionMessageId: 'question-1',
      recovered: true,
    });
  });
});
