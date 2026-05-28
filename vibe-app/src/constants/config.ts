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
