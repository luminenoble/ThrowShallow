import { useCallback, useEffect, useRef, useState } from 'react';

import { postSse } from '@/shared/api/sse';
import type { Citation } from '@/shared/api/types';

export type AskStreamStatus = 'idle' | 'streaming' | 'completed' | 'error';

export interface AskStreamState {
  status: AskStreamStatus;
  content: string;
  citations: Citation[];
  threadId?: string;
  messageId?: string;
  questionMessageId?: string;
  requestId?: string;
  recovered?: boolean;
  error?: string;
}

export interface AskRequest {
  question: string;
  threadId?: string;
  requestId?: string;
}

interface UseAskStreamOptions {
  kbId: string;
  token?: string | null;
  onComplete?: (result: { threadId?: string; messageId?: string }) => void;
}

const INITIAL_STATE: AskStreamState = {
  status: 'idle',
  content: '',
  citations: [],
};

function textValue(data: unknown, key: string): string | undefined {
  const value = (data as Record<string, unknown> | undefined)?.[key];
  return typeof value === 'string' ? value : undefined;
}

export function reduceAskStreamEvent(
  state: AskStreamState,
  event: string,
  data: unknown,
): AskStreamState {
  if (event === 'meta') {
    return {
      ...state,
      threadId: textValue(data, 'thread_id') ?? state.threadId,
      messageId: textValue(data, 'message_id') ?? state.messageId,
      questionMessageId: textValue(data, 'question_message_id') ?? state.questionMessageId,
      requestId: textValue(data, 'request_id') ?? state.requestId,
      recovered:
        typeof (data as { recovered?: unknown } | undefined)?.recovered === 'boolean'
          ? (data as { recovered: boolean }).recovered
          : state.recovered,
    };
  }
  if (event === 'reset') {
    return { ...state, content: '', citations: [] };
  }
  if (event === 'delta') {
    return { ...state, content: state.content + (textValue(data, 'text') ?? '') };
  }
  if (event === 'citations') {
    const citations = (data as { citations?: Citation[] } | undefined)?.citations;
    return { ...state, citations: Array.isArray(citations) ? citations : [] };
  }
  if (event === 'done') {
    return { ...state, messageId: textValue(data, 'message_id') ?? state.messageId };
  }
  return state;
}

function errorMessage(error: unknown): string {
  if (error instanceof DOMException && error.name === 'AbortError') return '';
  if (error instanceof Error) return error.message;
  return '回答流异常中断，请重试';
}

export function useAskStream({ kbId, token, onComplete }: UseAskStreamOptions) {
  const [state, setState] = useState<AskStreamState>(INITIAL_STATE);
  const stateRef = useRef<AskStreamState>(INITIAL_STATE);
  const controllerRef = useRef<AbortController>();
  const requestIdRef = useRef(0);
  const lastRequestRef = useRef<AskRequest>();
  const onCompleteRef = useRef(onComplete);

  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);

  useEffect(
    () => () => {
      requestIdRef.current += 1;
      controllerRef.current?.abort();
    },
    [],
  );

  const ask = useCallback(
    async (request: AskRequest) => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      const requestId = ++requestIdRef.current;
      const persistedRequest = {
        ...request,
        requestId: request.requestId ?? createRequestId(),
      };
      const isRetry = request.requestId !== undefined;
      lastRequestRef.current = persistedRequest;

      let latest: AskStreamState = {
        ...INITIAL_STATE,
        status: 'streaming',
        threadId: request.threadId,
        requestId: persistedRequest.requestId,
        content: isRetry ? stateRef.current.content : '',
        citations: isRetry ? stateRef.current.citations : [],
      };
      stateRef.current = latest;
      setState(latest);

      await postSse(
        `/kbs/${kbId}/qa/ask`,
        {
          question: request.question,
          thread_id: request.threadId,
          request_id: persistedRequest.requestId,
        },
        token,
        {
          onEvent: (event, data) => {
            if (requestId !== requestIdRef.current) return;
            latest = reduceAskStreamEvent(latest, event, data);
            stateRef.current = latest;
            setState(latest);
          },
          onDone: () => {
            if (requestId !== requestIdRef.current) return;
            latest = { ...latest, status: 'completed' };
            stateRef.current = latest;
            setState(latest);
            onCompleteRef.current?.({
              threadId: latest.threadId,
              messageId: latest.messageId,
            });
          },
          onError: (error) => {
            if (requestId !== requestIdRef.current) return;
            const message = errorMessage(error);
            if (!message) return;
            latest = { ...latest, status: 'error', error: message };
            stateRef.current = latest;
            setState(latest);
          },
        },
        { signal: controller.signal },
      );
    },
    [kbId, token],
  );

  const retry = useCallback(async () => {
    if (lastRequestRef.current) await ask(lastRequestRef.current);
  }, [ask]);

  const reset = useCallback(() => {
    requestIdRef.current += 1;
    controllerRef.current?.abort();
    stateRef.current = INITIAL_STATE;
    setState(INITIAL_STATE);
  }, []);

  return {
    ...state,
    busy: state.status === 'streaming',
    ask,
    retry,
    reset,
  };
}

export function createRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `qa-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
