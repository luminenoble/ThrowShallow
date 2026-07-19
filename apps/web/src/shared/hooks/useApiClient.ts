import { useMemo } from 'react';
import { App as AntdApp } from 'antd';

import { ApiError, ApiNetworkError, apiFetch, type RequestOptions } from '@/shared/api/client';

import { useAuth } from './useAuth';

export interface ApiClient {
  token: string | null;
  request: <T>(path: string, opts?: RequestOptions) => Promise<T>;
}

/** 注入当前 token 的 API 客户端；遇 401 自动登出（RequireAuth 负责跳登录）。 */
export function useApiClient(): ApiClient {
  const token = useAuth((s) => s.token);
  const logout = useAuth((s) => s.logout);
  const { notification } = AntdApp.useApp();

  return useMemo<ApiClient>(
    () => ({
      token,
      request: async <T>(path: string, opts: RequestOptions = {}) => {
        try {
          return await apiFetch<T>(path, { ...opts, token });
        } catch (err) {
          if (err instanceof ApiNetworkError) {
            notification.error({
              key: 'api-network-error',
              message: '网络连接失败',
              description: err.message,
            });
          } else if (err instanceof ApiError && err.status === 401) {
            logout();
            notification.warning({
              key: 'auth-expired',
              message: '登录状态已失效',
              description: '请重新登录后继续操作',
            });
          } else if (err instanceof ApiError && err.status >= 500) {
            notification.error({
              key: 'api-server-error',
              message: '服务暂时不可用',
              description: err.message,
            });
          }
          throw err;
        }
      },
    }),
    [token, logout, notification],
  );
}
