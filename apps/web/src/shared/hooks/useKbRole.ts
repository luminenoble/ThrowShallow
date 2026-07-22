import { useQuery } from '@tanstack/react-query';

import type { Kb } from '@/shared/api/types';

import { useApiClient } from './useApiClient';

const ORDER: Record<string, number> = { viewer: 1, editor: 2, owner: 3 };

export interface KbRole {
  kb: Kb | null;
  role: string | null;
  loading: boolean;
  error: unknown;
  reload: () => void;
  can: (min: 'viewer' | 'editor' | 'owner') => boolean;
}

/** 拉取当前用户在该库的角色，驱动按钮级权限显隐（后端 RBAC 为准）。 */
export function useKbRole(kbId: string | undefined): KbRole {
  const client = useApiClient();
  const query = useQuery({
    queryKey: ['kb', kbId],
    enabled: Boolean(kbId),
    queryFn: () => client.request<Kb>(`/kbs/${kbId}`),
    // KbLayout 与具体业务页面会共同消费该查询；短时间复用缓存，避免路由切换重复请求。
    staleTime: 60_000,
  });
  const role = query.data?.role ?? null;
  return {
    kb: query.data ?? null,
    role,
    loading: query.isLoading,
    error: query.error,
    reload: () => {
      void query.refetch();
    },
    can: (min) => (role ? ORDER[role] >= ORDER[min] : false),
  };
}
