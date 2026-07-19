import type { ReactNode } from 'react';
import { useEffect, useState } from 'react';

import { ApiError, apiFetch } from '@/shared/api/client';
import type { ApiUser } from '@/shared/api/types';
import { useAuth } from '@/shared/hooks';

import { ErrorState, LoadingState } from './States';

/** 恢复持久化登录态，并在渲染业务路由前向 /auth/me 校验 Token。 */
export function AuthBootstrap({ children }: { children: ReactNode }) {
  const token = useAuth((state) => state.token);
  const hydrated = useAuth((state) => state.hydrated);
  const verified = useAuth((state) => state.verified);
  const setVerifiedUser = useAuth((state) => state.setVerifiedUser);
  const logout = useAuth((state) => state.logout);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!hydrated || !token || verified) return;

    let active = true;
    setError(null);
    void apiFetch<ApiUser>('/auth/me', { token })
      .then((user) => {
        if (active) setVerifiedUser(user);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        if (reason instanceof ApiError && reason.status === 401) {
          logout();
          return;
        }
        setError(reason instanceof Error ? reason.message : '登录状态校验失败');
      });

    return () => {
      active = false;
    };
  }, [attempt, hydrated, logout, setVerifiedUser, token, verified]);

  if (!hydrated || (token && !verified && !error)) {
    return <LoadingState tip="正在恢复登录状态…" />;
  }

  if (error) {
    return <ErrorState message={error} onRetry={() => setAttempt((value) => value + 1)} />;
  }

  return <>{children}</>;
}
