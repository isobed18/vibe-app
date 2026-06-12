/**
 * NotificationsContext — single source of truth for the unread badge.
 *
 * Seeds the unread count from the server, then keeps it live over a WebSocket
 * connection to /ws/notifications. Any screen can read `unreadCount`, trigger a
 * `refresh()` (e.g. on focus), or `reset()` after marking everything read.
 *
 * `lastNotification` carries the most recent pushed event so screens can show a
 * toast or prepend it to a list without a round-trip.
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
import { AppState } from "react-native";
import { API_URL } from "../constants/config";
import { notificationsApi } from "../services/api";
import { useAuth } from "./AuthContext";
import { useCelebration } from "./CelebrationContext";

const WS_BASE = API_URL.replace(/^http/, "ws");

export type LiveNotification = {
  id: string;
  type: string;
  title: string;
  body: string | null;
  related_id: string | null;
  created_at: string | null;
};

type NotificationsContextValue = {
  unreadCount: number;
  lastNotification: LiveNotification | null;
  connected: boolean;
  refresh: () => Promise<void>;
  reset: () => void;
  decrement: () => void;
  /** Set when a live "battle_matched" notification arrives — drives the global VS screen. */
  matchFoundMatchupId: string | null;
  clearMatchFound: () => void;
};

const NotificationsContext = createContext<NotificationsContextValue>({
  unreadCount: 0,
  lastNotification: null,
  connected: false,
  refresh: async () => {},
  reset: () => {},
  decrement: () => {},
  matchFoundMatchupId: null,
  clearMatchFound: () => {},
});

export function NotificationsProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [unreadCount, setUnreadCount] = useState(0);
  const [lastNotification, setLastNotification] = useState<LiveNotification | null>(null);
  const [connected, setConnected] = useState(false);
  const [matchFoundMatchupId, setMatchFoundMatchupId] = useState<string | null>(null);
  const clearMatchFound = useCallback(() => setMatchFoundMatchupId(null), []);
  const { celebrate } = useCelebration();
  const wsRef = useRef<WebSocket | null>(null);

  // Pull the authoritative unread count from the server.
  const refresh = useCallback(async () => {
    if (!user) return;
    try {
      const { data } = await notificationsApi.list({ limit: 1 });
      if (typeof data?.unread_count === "number") setUnreadCount(data.unread_count);
    } catch {}
  }, [user?.id]);

  const reset = useCallback(() => setUnreadCount(0), []);
  const decrement = useCallback(() => setUnreadCount((u) => Math.max(0, u - 1)), []);

  // Seed once the user is known.
  useEffect(() => {
    if (user) refresh();
    else {
      setUnreadCount(0);
      setLastNotification(null);
    }
  }, [user?.id, refresh]);

  // Live WebSocket connection with ping keep-alive + auto-reconnect.
  useEffect(() => {
    if (!user) return;

    let ws: WebSocket;
    let pingInterval: ReturnType<typeof setInterval>;
    let reconnectTimeout: ReturnType<typeof setTimeout>;
    let closed = false;

    const connect = async () => {
      const token = await SecureStore.getItemAsync("vibe_token");
      if (!token || closed) return;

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
          if (event.type === "notification" && event.data) {
            const notif = event.data as LiveNotification;
            setLastNotification(notif);
            setUnreadCount((prev) => prev + 1);
            // Instant feedback for reward-type notifications wherever the user
            // is in the app. CelebrationContext dedupes against the same moment
            // already celebrated locally (e.g. badge unlocked while posting).
            if (notif.type === "battle_matched" && notif.related_id) {
              // Opponent found while we were waiting → instant VS screen.
              setMatchFoundMatchupId(notif.related_id);
            } else if (notif.type === "achievement_unlocked") {
              celebrate({ kind: "badge", title: notif.title, subtitle: notif.body ?? undefined });
            } else if (notif.type === "streak_milestone" || notif.type === "streak_saved") {
              celebrate({ kind: "streak", title: notif.title, subtitle: notif.body ?? undefined });
            } else if (notif.type === "level_up") {
              celebrate({ kind: "levelup", title: notif.title, subtitle: notif.body ?? undefined });
            }
          }
        } catch {}
      };

      ws.onclose = () => {
        setConnected(false);
        clearInterval(pingInterval);
        if (!closed) reconnectTimeout = setTimeout(connect, 5_000);
      };

      ws.onerror = () => {
        try { ws.close(); } catch {}
      };
    };

    connect();

    // Re-sync the count whenever the app returns to the foreground (a push may
    // have been read elsewhere, or events missed while the socket was down).
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") refresh();
    });

    return () => {
      closed = true;
      clearInterval(pingInterval);
      clearTimeout(reconnectTimeout);
      sub.remove();
      try { ws?.close(); } catch {}
      setConnected(false);
    };
  }, [user?.id, refresh]);

  return (
    <NotificationsContext.Provider
      value={{ unreadCount, lastNotification, connected, refresh, reset, decrement, matchFoundMatchupId, clearMatchFound }}
    >
      {children}
    </NotificationsContext.Provider>
  );
}

export function useNotifications() {
  return useContext(NotificationsContext);
}
