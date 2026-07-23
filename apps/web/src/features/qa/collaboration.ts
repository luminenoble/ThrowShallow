import type { QaThread, SyncEventItem } from '@/shared/api/types';

export interface QaEventPlan {
  refreshThreads: boolean;
  refreshThreadId?: string;
  refreshMap: boolean;
  refreshNodeId?: string;
  focusNodeId?: string;
  notification?: 'asked' | 'adopted';
}

export function isThreadReadOnly(thread: QaThread | undefined, userId: string | undefined): boolean {
  return Boolean(thread && userId && thread.created_by !== userId);
}

export function markQaEventSeen(event: SyncEventItem, seen: Set<number>): boolean {
  if (seen.has(event.cursor)) return false;
  seen.add(event.cursor);
  if (seen.size > 1000) {
    const newest = event.cursor;
    seen.clear();
    seen.add(newest);
  }
  return true;
}

export function planQaEvent(
  event: SyncEventItem,
  currentUserId: string | undefined,
  activeThreadId: string | undefined,
): QaEventPlan | null {
  const actorId =
    event.actor_id ??
    (typeof event.payload.actor_id === 'string' ? event.payload.actor_id : undefined);
  const ownEvent = actorId === currentUserId;
  const threadId =
    typeof event.payload.thread_id === 'string' ? event.payload.thread_id : undefined;

  if (event.event_type === 'qa.asked') {
    return {
      refreshThreads: true,
      refreshThreadId: threadId === activeThreadId ? threadId : undefined,
      refreshMap: false,
      notification: ownEvent ? undefined : 'asked',
    };
  }
  if (event.event_type === 'qa.adopted') {
    const nodeId =
      typeof event.payload.adopted_node_id === 'string'
        ? event.payload.adopted_node_id
        : undefined;
    return {
      refreshThreads: false,
      refreshThreadId: threadId,
      refreshMap: true,
      refreshNodeId: nodeId,
      focusNodeId: ownEvent ? undefined : nodeId,
      notification: ownEvent ? undefined : 'adopted',
    };
  }
  return null;
}
