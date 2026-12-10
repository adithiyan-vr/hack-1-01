import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { registerAuthTokenGetter, shouldUseMocks } from '@/lib/api';
import { HAS_SUPABASE_CONFIG, supabase } from '@/lib/supabase';

export interface AuthUser {
  id: string;
  email: string;
  displayName: string;
  isMockSession: boolean;
}

interface AuthResult {
  error: string | null;
}

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  loading: boolean;
  isMockAuth: boolean;
  signIn: (email: string, password: string) => Promise<AuthResult>;
  signUp: (email: string, password: string, displayName?: string) => Promise<AuthResult>;
  signInDemo: () => Promise<AuthResult>;
  signOut: () => Promise<void>;
}

const MOCK_STORAGE_KEY = 'signaldesk_mock_session_v1';

interface StoredMockSession {
  user: AuthUser;
  accessToken: string;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const useMockAuth = shouldUseMocks() || !HAS_SUPABASE_CONFIG || !supabase;

  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const tokenRef = useRef<string | null>(null);

  tokenRef.current = accessToken;
  registerAuthTokenGetter(() => tokenRef.current);

  useEffect(() => {
    return () => registerAuthTokenGetter(null);
  }, []);

  useEffect(() => {
    let active = true;

    async function init() {
      if (useMockAuth) {
        try {
          const raw = localStorage.getItem(MOCK_STORAGE_KEY);
          if (raw) {
            const parsed = JSON.parse(raw) as StoredMockSession;
            if (active && parsed?.user && parsed?.accessToken) {
              setUser(parsed.user);
              setAccessToken(parsed.accessToken);
            }
          }
        } catch {
          localStorage.removeItem(MOCK_STORAGE_KEY);
        } finally {
          if (active) setLoading(false);
        }
        return;
      }

      if (!supabase) {
        if (active) setLoading(false);
        return;
      }

      const { data } = await supabase.auth.getSession();
      if (active) {
        const session = data.session;
        if (session?.user) {
          setUser({
            id: session.user.id,
            email: session.user.email ?? '',
            displayName:
              (session.user.user_metadata?.display_name as string | undefined) ??
              session.user.email?.split('@')[0] ??
              'Investor',
            isMockSession: false,
          });
          setAccessToken(session.access_token);
        }
        setLoading(false);
      }
    }

    void init();

    if (!useMockAuth && supabase) {
      const {
        data: { subscription },
      } = supabase.auth.onAuthStateChange((_event, session) => {
        if (session?.user) {
          setUser({
            id: session.user.id,
            email: session.user.email ?? '',
            displayName:
              (session.user.user_metadata?.display_name as string | undefined) ??
              session.user.email?.split('@')[0] ??
              'Investor',
            isMockSession: false,
          });
          setAccessToken(session.access_token);
        } else {
          setUser(null);
          setAccessToken(null);
        }
      });

      return () => {
        active = false;
        subscription.unsubscribe();
      };
    }

    return () => {
      active = false;
    };
  }, [useMockAuth]);

  const persistMockSession = useCallback((nextUser: AuthUser) => {
    const token = `mock-jwt-${nextUser.id}`;
    const payload: StoredMockSession = { user: nextUser, accessToken: token };
    localStorage.setItem(MOCK_STORAGE_KEY, JSON.stringify(payload));
    setUser(nextUser);
    setAccessToken(token);
  }, []);

  const signIn = useCallback(
    async (email: string, password: string): Promise<AuthResult> => {
      const trimmedEmail = email.trim().toLowerCase();
      if (!trimmedEmail || !trimmedEmail.includes('@')) {
        return { error: 'Please enter a valid email address.' };
      }
      if (password.length < 6) {
        return { error: 'Password must be at least 6 characters.' };
      }

      if (useMockAuth) {
        persistMockSession({
          id: 'demo-user-aarav',
          email: trimmedEmail,
          displayName: trimmedEmail.split('@')[0] || 'Aarav',
          isMockSession: true,
        });
        return { error: null };
      }

      if (!supabase) return { error: 'Supabase is not configured.' };
      const { error } = await supabase.auth.signInWithPassword({
        email: trimmedEmail,
        password,
      });
      return { error: error ? error.message : null };
    },
    [persistMockSession, useMockAuth]
  );

  const signUp = useCallback(
    async (email: string, password: string, displayName?: string): Promise<AuthResult> => {
      const trimmedEmail = email.trim().toLowerCase();
      if (!trimmedEmail || !trimmedEmail.includes('@')) {
        return { error: 'Please enter a valid email address.' };
      }
      if (password.length < 6) {
        return { error: 'Password must be at least 6 characters.' };
      }

      if (useMockAuth) {
        persistMockSession({
          id: 'demo-user-aarav',
          email: trimmedEmail,
          displayName: displayName?.trim() || trimmedEmail.split('@')[0] || 'Investor',
          isMockSession: true,
        });
        return { error: null };
      }

      if (!supabase) return { error: 'Supabase is not configured.' };
      const { error } = await supabase.auth.signUp({
        email: trimmedEmail,
        password,
        options: {
          data: {
            display_name: displayName?.trim() || trimmedEmail.split('@')[0],
          },
        },
      });
      return { error: error ? error.message : null };
    },
    [persistMockSession, useMockAuth]
  );

  const signInDemo = useCallback(async (): Promise<AuthResult> => {
    if (!useMockAuth) {
      return { error: 'Demo login is only available when mock mode is enabled.' };
    }
    persistMockSession({
      id: 'demo-user-aarav',
      email: 'aarav@signaldesk.local',
      displayName: 'Aarav',
      isMockSession: true,
    });
    return { error: null };
  }, [persistMockSession, useMockAuth]);

  const signOut = useCallback(async () => {
    if (useMockAuth) {
      localStorage.removeItem(MOCK_STORAGE_KEY);
      setUser(null);
      setAccessToken(null);
      return;
    }
    if (supabase) {
      await supabase.auth.signOut();
    }
    setUser(null);
    setAccessToken(null);
  }, [useMockAuth]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      accessToken,
      loading,
      isMockAuth: useMockAuth,
      signIn,
      signUp,
      signInDemo,
      signOut,
    }),
    [accessToken, loading, signIn, signInDemo, signOut, signUp, useMockAuth, user]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
