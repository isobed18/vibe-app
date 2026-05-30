import axios from "axios";
import * as SecureStore from "expo-secure-store";
import { API_URL } from "../constants/config";

const api = axios.create({ baseURL: API_URL });

export function isAuthExpiredError(err: unknown) {
  return axios.isAxiosError(err) && [401, 403].includes(err.response?.status ?? 0);
}

api.interceptors.request.use(async (config) => {
  const token = await SecureStore.getItemAsync("vibe_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (err) => {
    return Promise.reject(err);
  }
);

// ── Auth ──────────────────────────────────────────────────────────────
export const authApi = {
  register: (data: { username: string; email: string; password: string; gender?: string | null }) =>
    api.post("/auth/register", data),
  updateProfile: (data: { bio?: string; avatar_url?: string; gender?: string }) =>
    api.patch("/auth/me", data),
  login: (data: { email: string; password: string }) =>
    api.post("/auth/login", data),
  me: () => api.get("/auth/me"),
  updateMe: (data: { bio?: string; avatar_url?: string }) =>
    api.patch("/auth/me", data),
  registerPushToken: (push_token: string) =>
    api.post("/auth/push-token", { push_token }),
  checkIn: () => api.post("/auth/check-in"),
};

// ── Leaderboard ───────────────────────────────────────────────────────
export const leaderboardApi = {
  top: (metric: "rank_points" | "xp" = "rank_points", limit = 50) =>
    api.get("/users/leaderboard", { params: { metric, limit } }),
};

// ── Achievements / Badges ─────────────────────────────────────────────
export const achievementsApi = {
  mine: () => api.get("/users/me/achievements"),
};

// ── Daily outfit-post streak (7-fire week view) ───────────────────────
export const streakApi = {
  week: () => api.get("/users/me/streak"),
};

// ── Vibes ─────────────────────────────────────────────────────────────
export const vibesApi = {
  current: () => api.get("/vibes/current"),
  list: () => api.get("/vibes"),
  get: (id: string) => api.get(`/vibes/${id}`),
  create: (data: {
    week_number: number;
    prompt_text: string;
    emoji: string;
    description: string;
    start_at: string;
    end_at: string;
  }) => api.post("/vibes", data),
};

// ── Leagues ───────────────────────────────────────────────────────────
export const leaguesApi = {
  list: (params?: { search?: string; my_leagues?: boolean }) =>
    api.get("/leagues", { params }),
  get: (id: string) => api.get(`/leagues/${id}`),
  create: (data: { name: string; description?: string; league_type: string; max_members?: number }) =>
    api.post("/leagues", data),
  join: (id: string, join_code?: string) =>
    api.post(`/leagues/${id}/join`, null, { params: { join_code } }),
  leave: (id: string) => api.post(`/leagues/${id}/leave`),
  matchups: (id: string, vibe_id?: string) =>
    api.get(`/leagues/${id}/matchups`, { params: { vibe_id } }),
  generateMatchups: (league_id: string, vibe_id: string) =>
    api.post(`/leagues/${league_id}/matchups/generate`, null, { params: { vibe_id } }),
  resolveMatchups: (league_id: string, vibe_id: string) =>
    api.post(`/leagues/${league_id}/matchups/resolve`, null, { params: { vibe_id } }),
};

// ── Posts ─────────────────────────────────────────────────────────────
export const postsApi = {
  feed: (params?: { page?: number; limit?: number; vibe_id?: string; league_id?: string; following?: boolean; include_own?: boolean }) =>
    api.get("/posts/feed", { params }),
  mine: () => api.get("/posts/mine"),
  get: (id: string) => api.get(`/posts/${id}`),
  create: (formData: FormData) =>
    api.post("/posts", formData, { headers: { "Content-Type": "multipart/form-data" } }),
  toggleVisibility: (id: string, visibility: string) =>
    api.patch(`/posts/${id}/visibility`, null, { params: { visibility } }),
  delete: (id: string) => api.delete(`/posts/${id}`),
};

// ── Ratings ───────────────────────────────────────────────────────────
export const ratingsApi = {
  rate: (post_id: string, score: number) =>
    api.post("/ratings", { post_id, score }),
};

// ── Swipe (Style Minigame) ────────────────────────────────────────────
export const swipeApi = {
  feed: (limit = 20, category?: string) =>
    api.get("/swipe/feed", { params: { limit, category } }),
  swipe: (item_id: string, action: string) =>
    api.post("/swipe/", { item_id, action }),
  stats: () => api.get("/swipe/stats"),
  seed: (count = 20) => api.post("/swipe/seed", null, { params: { count } }),
};

// ── Wardrobe ──────────────────────────────────────────────────────────
export const wardrobeApi = {
  list: () => api.get("/ai/wardrobe/items"),
  addItem: (formData: FormData) =>
    api.post("/ai/wardrobe/items", formData, { headers: { "Content-Type": "multipart/form-data" }, timeout: 150000 }),
  deleteItem: (id: string) => api.delete(`/ai/wardrobe/items/${id}`),
  styles: () => api.get("/ai/wardrobe/styles"),
  suggest: (top_k_per_style = 2) =>
    api.get("/ai/wardrobe/suggest", { params: { top_k_per_style }, timeout: 45000 }),
  suggestForStyle: (target_style: string, top_k = 5) =>
    api.get("/ai/wardrobe/suggest/style", { params: { target_style, top_k }, timeout: 90000 }),
  complete: (item_id: string, top_k_per_style = 2) =>
    api.get("/ai/wardrobe/complete", { params: { item_id, top_k_per_style }, timeout: 45000 }),
  // Outfit Transformer (Polyvore-trained) — outfits from your own wardrobe.
  // Pass item_id to only get outfits that INCLUDE that item.
  recommendOutfits: (top_k = 5, item_id?: string) =>
    api.get("/ai/wardrobe/recommend", {
      params: { top_k, ...(item_id ? { item_id } : {}) }, timeout: 90000,
    }),
  completeLook: (item_id: string, top_k = 5) =>
    api.get("/ai/wardrobe/recommend/complete", { params: { item_id, top_k }, timeout: 90000 }),
  // CIR over the FULL Polyvore catalog (gender-filtered). Seed = your item ids.
  recommendFromPolyvore: (item_ids: string[], target_category = "", top_k = 8) =>
    api.get("/ai/wardrobe/recommend/polyvore", {
      params: { item_ids: item_ids.join(","), target_category, top_k }, timeout: 90000,
    }),
  // Fill one slot of a composed outfit from wardrobe (FITB) or polyvore (CIR).
  fillSlot: (slot: string, seedIds: string[], source: "wardrobe" | "polyvore" = "wardrobe", top_k = 8) =>
    api.get("/ai/wardrobe/fill-slot", {
      params: { slot, seed: seedIds.join(","), source, top_k }, timeout: 90000,
    }),
  // Compatibility score for a composed outfit.
  scoreOutfit: (item_ids: string[]) =>
    api.post("/ai/wardrobe/score", { item_ids }, { timeout: 90000 }),
  // Save / list / delete user-composed outfits.
  saveOutfit: (item_ids: string[], name?: string) =>
    api.post("/ai/wardrobe/outfits", { item_ids, name }, { timeout: 90000 }),
  listOutfits: () => api.get("/ai/wardrobe/outfits"),
  deleteOutfit: (id: string) => api.delete(`/ai/wardrobe/outfits/${id}`),
  react: (outfit_hash: string, reaction: "saved" | "rejected", item_ids: string, style?: string, combined_score?: number) =>
    api.post("/ai/wardrobe/react", null, { params: { outfit_hash, reaction, item_ids, style, combined_score } }),
  saved: () => api.get("/ai/wardrobe/saved"),
  tryOn: (formData: FormData) =>
    api.post("/ai/wardrobe/try-on", formData, { headers: { "Content-Type": "multipart/form-data" }, timeout: 120000 }),
};

// ── Likes ─────────────────────────────────────────────────────────────
export const likesApi = {
  toggle: (postId: string) => api.post(`/posts/${postId}/like`),
  status: (postId: string) => api.get(`/posts/${postId}/like`),
};

// ── Comments ──────────────────────────────────────────────────────────
export const commentsApi = {
  list: (postId: string) => api.get(`/posts/${postId}/comments`),
  add: (postId: string, text: string) => api.post(`/posts/${postId}/comments`, { text }),
  delete: (postId: string, commentId: string) => api.delete(`/posts/${postId}/comments/${commentId}`),
};

// NOTE: The post-creation VLM "vibe check" was removed by product decision.
// Posting now shows a post overview + instant feedback + VS battle animation
// instead of an AI evaluation. (Endpoint kept server-side but no longer called.)

// ── Follows & Social Graph ────────────────────────────────────────────
export const followsApi = {
  follow: (userId: string) => api.post(`/follows/${userId}`),
  unfollow: (userId: string) => api.delete(`/follows/${userId}`),
  followers: (userId: string, params?: { skip?: number; limit?: number }) =>
    api.get(`/users/${userId}/followers`, { params }),
  following: (userId: string, params?: { skip?: number; limit?: number }) =>
    api.get(`/users/${userId}/following`, { params }),
  profile: (userId: string) => api.get(`/users/${userId}/profile`),
};

// ── Battles ───────────────────────────────────────────────────────────
export const battlesApi = {
  feed: (params: { page: number; limit: number; league_id?: string }) => api.get("/feed/battles", { params }),
  active: () => api.get("/battles/active"),
  rankedStatus: (vibeId?: string) => api.get(`/battles/ranked/status${vibeId ? `?vibe_id=${vibeId}` : ''}`),
  rankedEnter: (vibeId: string, postId: string) => api.post("/battles/ranked/enter", { vibe_id: vibeId, post_id: postId }),
  get: (id: string) => api.get(`/battles/${id}`),
  challenge: (opponentId: string, vibeId: string) => api.post("/battles/custom/challenge", { opponent_id: opponentId, vibe_id: vibeId }),
};

// ── Seasons ───────────────────────────────────────────────────────────
export const seasonsApi = {
  active: () => api.get("/seasons/active"),
  list: () => api.get("/seasons"),
  create: (data: { name: string; start_date: string; end_date: string }) =>
    api.post("/seasons", data),
  launch: (seasonId: string) => api.post(`/seasons/${seasonId}/launch`),
  close: (seasonId: string) => api.post(`/seasons/${seasonId}/close`),
};

// ── Notifications ─────────────────────────────────────────────────────
export const notificationsApi = {
  list: (params?: { skip?: number; limit?: number; unread_only?: boolean }) =>
    api.get("/notifications", { params }),
  markRead: (id: string) => api.patch(`/notifications/${id}/read`),
  markAllRead: () => api.patch("/notifications/read-all"),
};

export default api;
