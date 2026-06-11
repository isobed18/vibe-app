import React, { createContext, useContext, useEffect, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { authApi, isAuthExpiredError } from "../services/api";

export type RankTier = "iron" | "bronze" | "silver" | "gold" | "platinum" | "diamond" | "master" | "grandmaster";

export type User = {
  id: string;
  username: string;
  email: string;
  avatar_url: string | null;
  bio: string | null;
  total_points: number;
  xp: number;
  level: number;
  rank_tier: RankTier;
  rank_points: number;
  followers_count: number;
  following_count: number;
  current_streak: number;
  longest_streak: number;
  post_streak?: number;
  longest_post_streak?: number;
  battle_streak?: number;
  longest_battle_streak?: number;
  battle_wins?: number;
  weekly_battle_wins?: number;
  gender?: "male" | "female" | null;
  is_admin: boolean;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  authUnavailable: boolean;
  hasStoredToken: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (username: string, email: string, password: string, gender?: string | null) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
};

const AuthContext = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [authUnavailable, setAuthUnavailable] = useState(false);
  const [hasStoredToken, setHasStoredToken] = useState(false);

  useEffect(() => {
    (async () => {
      const token = await SecureStore.getItemAsync("vibe_token");
      setHasStoredToken(Boolean(token));
      if (token) {
        try {
          const { data } = await authApi.me();
          setUser(data);
          setAuthUnavailable(false);
        } catch (err) {
          if (isAuthExpiredError(err)) {
            await SecureStore.deleteItemAsync("vibe_token");
            setHasStoredToken(false);
            setUser(null);
          } else {
            setAuthUnavailable(true);
          }
        }
      }
      setLoading(false);
    })();
  }, []);

  const login = async (email: string, password: string) => {
    const { data } = await authApi.login({ email, password });
    await SecureStore.setItemAsync("vibe_token", data.access_token);
    setHasStoredToken(true);
    setAuthUnavailable(false);
    setUser(data.user);
  };

  const register = async (username: string, email: string, password: string, gender?: string | null) => {
    const { data } = await authApi.register({ username, email, password, gender });
    await SecureStore.setItemAsync("vibe_token", data.access_token);
    setHasStoredToken(true);
    setAuthUnavailable(false);
    setUser(data.user);
  };

  const logout = async () => {
    await SecureStore.deleteItemAsync("vibe_token");
    setHasStoredToken(false);
    setAuthUnavailable(false);
    setUser(null);
  };

  const refresh = async () => {
    try {
      const { data } = await authApi.me();
      setAuthUnavailable(false);
      setUser(data);
    } catch (err) {
      if (isAuthExpiredError(err)) {
        await logout();
      } else {
        setAuthUnavailable(true);
      }
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, authUnavailable, hasStoredToken, login, register, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
};
