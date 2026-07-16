import { useMemo } from 'react';

import { ApiError, apiFetch, type RequestOptions } from '@/shared/api/client';

import { useAuth } from './useAuth';

export interface ApiClient {
  token: string | null;
  request: <T>(path: string, opts?: RequestOptions) => Promise<T>;
}

/** 注入当前 token 的 API 客户端；遇 401 自动登出（RequireAuth 负责跳登录）。 */
export function useApiClient(): ApiClient {
  const token = useAuth((s) => s.token);
  const logout = useAuth((s) => s.logout);

  return useMemo<ApiClient>(
    () => ({
      token,
      request: async <T,>(path: string, opts: RequestOptions = {}) => {
        try {
          return await apiFetch<T>(path, { ...opts, token });
        } catch (err) {
          if (err instanceof ApiError && err.status === 401) logout();
          throw err;
        }
      },
    }),
    [token, logout],
  );
}
