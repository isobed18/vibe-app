import Constants from "expo-constants";

/**
 * Auto-detect the dev machine's LAN IP from Expo's debugger host.
 * Falls back to localhost if not available (web, production, etc.).
 */
function getDevServerIP(): string {
  // Expo sets debuggerHost as "IP:PORT" when running on a device
  const constants = Constants as typeof Constants & {
    manifest2?: { extra?: { expoGo?: { debuggerHost?: string } } };
  };
  const debuggerHost =
    constants.expoConfig?.hostUri ?? constants.manifest2?.extra?.expoGo?.debuggerHost;
  if (debuggerHost) {
    const ip = debuggerHost.split(":")[0];
    if (ip && ip !== "127.0.0.1") return ip;
  }
  return "localhost";
}

const DEV_IP = getDevServerIP();
const DEFAULT_API_URL = `http://${DEV_IP}:8000`;

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? DEFAULT_API_URL;

if (__DEV__) {
  console.log(`[config] API_URL = ${API_URL} (dev IP: ${DEV_IP})`);
}

export function normalizeMediaUrl(url: string | null | undefined) {
  if (!url) return url;
  if (/^https?:\/\//i.test(url)) return url;
  const path = url.startsWith("/") ? url : `/${url}`;
  return `${API_URL}${path}`;
}

export function colorWithAlpha(color: string, alpha: number): string {
  const normalized = color.trim();
  if (!normalized.startsWith("#")) return normalized;

  const hex = normalized.slice(1);
  if (hex.length !== 6) return normalized;

  const red = Number.parseInt(hex.slice(0, 2), 16);
  const green = Number.parseInt(hex.slice(2, 4), 16);
  const blue = Number.parseInt(hex.slice(4, 6), 16);
  if ([red, green, blue].some(Number.isNaN)) return normalized;

  return `rgba(${red},${green},${blue},${Math.max(0, Math.min(1, alpha))})`;
}

export const LIGHT_COLORS = {
  bg: "#F8F4F0",
  surface: "#FAF6F0",
  card: "#F2EDE6",
  border: "#E2D8CE",
  primary: "#E27A5F",
  primaryDark: "#C9654B",
  accent: "#A8B5A2",
  accentAlt: "#D8A7B5",
  gold: "#E8C39E",
  text: "#2C2C2C",
  textMuted: "#6B6B6B",
  star: "#D99B35",
  success: "#5E9B67",
  danger: "#D45D5D",
  overlay: "rgba(44,44,44,0.72)",
};

export const DARK_COLORS = {
  bg: "#1C1917",
  surface: "#2A2724",
  card: "#34302C",
  border: "#49423C",
  primary: "#FF8A65",
  primaryDark: "#E27A5F",
  accent: "#B7C5B0",
  accentAlt: "#E1B1C0",
  gold: "#F1C98F",
  text: "#F8F4F0",
  textMuted: "#B6ADA5",
  star: "#F2B64B",
  success: "#79B982",
  danger: "#F07171",
  overlay: "rgba(28,25,23,0.76)",
};

export const COLORS = LIGHT_COLORS;
export type AppColors = typeof LIGHT_COLORS;

export const FONTS = {
  heading: { fontWeight: "700" as const },
  sub: { fontWeight: "500" as const },
};
