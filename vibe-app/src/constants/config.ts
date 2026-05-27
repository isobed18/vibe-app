const DEFAULT_API_URL = "http://192.168.1.5:8000";

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? DEFAULT_API_URL;

if (!process.env.EXPO_PUBLIC_API_URL) {
  console.warn(`EXPO_PUBLIC_API_URL is not set. Falling back to ${DEFAULT_API_URL}`);
}

export function normalizeMediaUrl(url: string | null | undefined) {
  if (!url) return url;
  if (/^https?:\/\//i.test(url)) return url;
  const path = url.startsWith("/") ? url : `/${url}`;
  return `${API_URL}${path}`;
}

export const COLORS = {
  bg: "#0a0a0a",
  surface: "#141414",
  card: "#1e1e1e",
  border: "#2a2a2a",
  primary: "#a855f7",      // purple — the brand color
  primaryDark: "#7c3aed",
  accent: "#f472b6",       // pink
  text: "#f5f5f5",
  textMuted: "#888",
  star: "#f59e0b",
  success: "#22c55e",
  danger: "#ef4444",
};

export const FONTS = {
  heading: { fontWeight: "700" as const },
  sub: { fontWeight: "500" as const },
};
