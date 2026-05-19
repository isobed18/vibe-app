import React, { createContext, useContext, useEffect, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { authApi } from "../services/api";

export type RankTier = "iron" | "bronze" | "silver" | "gold" | "platinum" | "diamond";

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
  is_admin: boolean;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (username: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
};

const AuthContext = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      const token = await SecureStore.getItemAsync("vibe_token");
      if (token) {
        try {
          const { data } = await authApi.me();
          setUser(data);
        } catch {
          await SecureStore.deleteItemAsync("vibe_token");
        }
      }
      setLoading(false);
    })();
  }, []);

  const login = async (email: string, password: string) => {
    const { data } = await authApi.login({ email, password });
    await SecureStore.setItemAsync("vibe_token", data.access_token);
    setUser(data.user);
  };

  const register = async (username: string, email: string, password: string) => {
    const { data } = await authApi.register({ username, email, password });
    await SecureStore.setItemAsync("vibe_token", data.access_token);
    setUser(data.user);
  };

  const logout = async () => {
    await SecureStore.deleteItemAsync("vibe_token");
    setUser(null);
  };

  const refresh = async () => {
    try {
      const { data } = await authApi.me();
      setUser(data);
    } catch {}
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
};
