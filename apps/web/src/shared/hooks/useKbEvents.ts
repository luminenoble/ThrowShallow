import { useEffect, useRef } from 'react';

import type { SyncEventItem } from '@/shared/api/types';

import { useApiClient } from './useApiClient';

interface EventsResponse {
  events: SyncEventItem[];
  cursor: number;
}

/** 协同事件订阅：3s 轮询占位（正式实现切 WebSocket，业务代码不变）。 */
export function useKbEvents(
  kbId: string | undefined,
  handler: (events: SyncEventItem[]) => void,
  intervalMs = 3000,
): void {
  const client = useApiClient();
  const cursorRef = useRef(0);
  const handlerRef = useRef(handler);
  handlerRef.current = handler;

  useEffect(() => {
    if (!kbId) return;
    let active = true;

    const poll = async () => {
      try {
        const data = await client.request<EventsResponse>(
          `/kbs/${kbId}/events?since=${cursorRef.current}`,
        );
        if (!active) return;
        if (data.events.length > 0) {
          cursorRef.current = data.cursor;
          handlerRef.current(data.events);
        }
      } catch {
        /* 轮询失败静默重试 */
      }
    };

    const timer = setInterval(poll, intervalMs);
    void poll();
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [kbId, intervalMs, client]);
}
