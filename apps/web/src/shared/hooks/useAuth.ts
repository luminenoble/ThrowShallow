import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { ApiUser } from '@/shared/api/types';

interface AuthState {
  token: string | null;
  user: ApiUser | null;
  hydrated: boolean;
  verified: boolean;
  setAuth: (token: string, user: ApiUser) => void;
  setVerifiedUser: (user: ApiUser) => void;
  finishHydration: () => void;
  logout: () => void;
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      hydrated: false,
      verified: false,
      setAuth: (token, user) => set({ token, user, verified: true }),
      setVerifiedUser: (user) => set({ user, verified: true }),
      finishHydration: () => set({ hydrated: true }),
      logout: () => set({ token: null, user: null, verified: true }),
    }),
    {
      name: 'ra-auth',
      partialize: (state) => ({ token: state.token, user: state.user }),
      onRehydrateStorage: () => (state) => state?.finishHydration(),
    },
  ),
);
