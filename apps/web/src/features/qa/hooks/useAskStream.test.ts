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
});
