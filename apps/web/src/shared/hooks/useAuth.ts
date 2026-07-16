import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { ApiUser } from '@/shared/api/types';

interface AuthState {
  token: string | null;
  user: ApiUser | null;
  setAuth: (token: string, user: ApiUser) => void;
  logout: () => void;
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      setAuth: (token, user) => set({ token, user }),
      logout: () => set({ token: null, user: null }),
    }),
    { name: 'ra-auth' },
  ),
);
