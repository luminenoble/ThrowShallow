import type { QaMessage } from '@/shared/api/types';

export interface PendingQuestion {
  content: string;
  initialMessageCount: number;
}

export function shouldShowPendingQuestion(
  pending: PendingQuestion | undefined,
  messages: QaMessage[],
): boolean {
  return Boolean(pending && messages.length <= pending.initialMessageCount);
}

export function questionForAnswer(messages: QaMessage[], answerId: string): QaMessage | undefined {
  const answerIndex = messages.findIndex((message) => message.id === answerId);
  if (answerIndex < 0) return undefined;
  for (let index = answerIndex - 1; index >= 0; index -= 1) {
    if (messages[index].role === 'user') return messages[index];
  }
  return undefined;
}
