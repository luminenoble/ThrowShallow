import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import type { ApiUser } from '@/shared/api/types';

let useAuth: (typeof import('./useAuth'))['useAuth'];

beforeAll(async () => {
  const values = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
    clear: () => values.clear(),
    key: (index: number) => [...values.keys()][index] ?? null,
    get length() {
      return values.size;
    },
  });
  ({ useAuth } = await import('./useAuth'));
});

beforeEach(() => {
  useAuth.setState({
    token: null,
    user: null,
    hydrated: true,
    verified: false,
  });
});

afterAll(() => {
  vi.unstubAllGlobals();
});

const user: ApiUser = {
  id: 'user-1',
  email: 'user@example.com',
  display_name: '测试用户',
};

describe('useAuth', () => {
  it('登录成功后保存用户并将 Token 标记为已验证', () => {
    useAuth.getState().setAuth('token-1', user);

    expect(useAuth.getState()).toMatchObject({
      token: 'token-1',
      user,
      verified: true,
    });
  });

  it('/auth/me 校验成功后刷新用户信息', () => {
    useAuth.setState({ token: 'persisted-token', verified: false });
    const refreshed = { ...user, display_name: '新昵称' };
    useAuth.getState().setVerifiedUser(refreshed);

    expect(useAuth.getState()).toMatchObject({
      token: 'persisted-token',
      user: refreshed,
      verified: true,
    });
  });

  it('退出后清理 Token 和用户', () => {
    useAuth.getState().setAuth('token-1', user);
    useAuth.getState().logout();

    expect(useAuth.getState()).toMatchObject({
      token: null,
      user: null,
      verified: true,
    });
  });
});
