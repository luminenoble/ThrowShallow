import { describe, expect, it } from 'vitest';

import type { QaMessage } from '@/shared/api/types';

import { questionForAnswer, shouldShowPendingQuestion } from './messageOrder';

const messages: QaMessage[] = [
  {
    id: 'question-1',
    thread_id: 'thread-1',
    role: 'user',
    content_md: '问题一',
    citations: [],
  },
  {
    id: 'answer-1',
    thread_id: 'thread-1',
    role: 'assistant',
    content_md: '回答一',
    citations: [],
  },
];

describe('QA 消息显示顺序', () => {
  it('在持久化消息刷新前显示即时问题，刷新后去重', () => {
    const pending = { content: '问题二', initialMessageCount: 2 };
    expect(shouldShowPendingQuestion(pending, messages)).toBe(true);
    expect(shouldShowPendingQuestion(pending, [...messages, messages[0], messages[1]])).toBe(false);
  });

  it('为回答选择其上方最近的用户问题', () => {
    expect(questionForAnswer(messages, 'answer-1')?.id).toBe('question-1');
  });
});
