import { create } from 'zustand'
import type { AuthResponse, AuthUser } from '@/types/api'

interface AuthState {
  user: AuthUser | null
  csrfToken: string
  setSession: (session: AuthResponse) => void
  clearSession: () => void
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  csrfToken: '',
  setSession: (session) => set({ user: session.user, csrfToken: session.csrf_token }),
  clearSession: () => set({ user: null, csrfToken: '' }),
}))
