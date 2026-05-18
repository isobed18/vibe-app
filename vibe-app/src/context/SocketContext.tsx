/**
 * WebSocket context for Vibe real-time features.
 *
 * Usage:
 *   useLeagueSocket(leagueId)     → standings & battle events for a league room
 *   useNotificationSocket()        → personal notification events
 */

import React, {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  useCallback,
} from "react";
import * as SecureStore from "expo-secure-store";
import { API_URL } from "../constants/config";
import { useAuth } from "./AuthContext";

// Convert http(s):// → ws(s)://
const WS_BASE = API_URL.replace(/^http/, "ws");

// ── Event types ────────────────────────────────────────────────────────────

export type SocketEvent =
  | { type: "rating_update"; data: { matchup_id: string; post_id: string; new_avg: number; rating_count: number } }
  | { type: "matchup_resolved"; data: { matchup_id: string; winner_id: string | null; challenger_id: string; opponent_id: string } }
  | { type: "standing_update"; data: { league_id: string; standings: any[] } }
  | { type: "new_follower"; data: { follower_id: string; follower_username: string } }
  | { type: "notification"; data: { id: string; title: string; body: string; type: string } }
  | { type: "pong" };

// ── League socket hook ──────────────────────────────────────────────────────

export function useLeagueSocket(leagueId: string | null) {
  const { user } = useAuth();
  const wsRef = useRef<WebSocket | null>(null);
  const [lastEvent, setLastEvent] = useState<SocketEvent | null>(null);
  const [standings, setStandings] = useState<any[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!leagueId || !user) return;

    let ws: WebSocket;
    let pingInterval: ReturnType<typeof setInterval>;
    let reconnectTimeout: ReturnType<typeof setTimeout>;

    const connect = async () => {
      const token = await SecureStore.getItemAsync("vibe_token");
      if (!token) return;

      ws = new WebSocket(`${WS_BASE}/ws/leagues/${leagueId}?token=${token}`);
      wsRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        pingInterval = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) ws.send("ping");
        }, 30_000);
      };

      ws.onmessage = (e) => {
        try {
          const event: SocketEvent = JSON.parse(e.data);
          setLastEvent(event);
          if (event.type === "standing_update") {
            setStandings(event.data.standings);
          }
        } catch {}
      };

      ws.onclose = () => {
        setConnected(false);
        clearInterval(pingInterval);
        // Auto-reconnect after 5s
        reconnectTimeout = setTimeout(connect, 5_000);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      clearInterval(pingInterval);
      clearTimeout(reconnectTimeout);
      ws?.close();
      setConnected(false);
    };
  }, [leagueId, user?.id]);

  return { lastEvent, standings, connected };
}

// ── Notification socket hook ────────────────────────────────────────────────

export function useNotificationSocket() {
  const { user } = useAuth();
  const wsRef = useRef<WebSocket | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [lastNotification, setLastNotification] = useState<any>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!user) return;

    let ws: WebSocket;
    let pingInterval: ReturnType<typeof setInterval>;
    let reconnectTimeout: ReturnType<typeof setTimeout>;

    const connect = async () => {
      const token = await SecureStore.getItemAsync("vibe_token");
      if (!token) return;

      ws = new WebSocket(`${WS_BASE}/ws/notifications?token=${token}`);
      wsRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        pingInterval = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) ws.send("ping");
        }, 30_000);
      };

      ws.onmessage = (e) => {
        try {
          const event = JSON.parse(e.data);
          if (event.type === "notification") {
            setLastNotification(event.data);
            setUnreadCount((prev) => prev + 1);
          }
        } catch {}
      };

      ws.onclose = () => {
        setConnected(false);
        clearInterval(pingInterval);
        reconnectTimeout = setTimeout(connect, 5_000);
      };

      ws.onerror = () => ws.close();
    };

    connect();

    return () => {
      clearInterval(pingInterval);
      clearTimeout(reconnectTimeout);
      ws?.close();
      setConnected(false);
    };
  }, [user?.id]);

  const clearUnread = useCallback(() => setUnreadCount(0), []);

  return { unreadCount, lastNotification, clearUnread, connected };
}
