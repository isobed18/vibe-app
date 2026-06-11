import React, { useCallback, useEffect, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { notificationsApi } from "../src/services/api";
import { colorWithAlpha } from "../src/constants/config";
import { useNotifications } from "../src/context/NotificationsContext";
import { useSettings } from "../src/context/SettingsContext";

type Notif = {
  id: string;
  type: string;
  title: string;
  body: string | null;
  related_id: string | null;
  is_read: boolean;
  created_at: string;
};

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (isNaN(then)) return "";
  const diff = Math.max(0, Date.now() - then);
  const m = Math.floor(diff / 60000);
  if (m < 1) return "şimdi";
  if (m < 60) return `${m}d`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}s`;
  const d = Math.floor(h / 24);
  return `${d}g`;
}

export default function NotificationsScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const s = getStyles(colors);
  
  // Per-type icon + accent so the feed of notifications is scannable at a glance.
  const TYPE_META: Record<string, { icon: keyof typeof Ionicons.glyphMap; color: string }> = {
    new_follower: { icon: "person-add", color: "#3b82f6" },
    matchup_resolved: { icon: "flash", color: "#f59e0b" },
    battle_update: { icon: "flash", color: "#f59e0b" },
    season_reward: { icon: "gift", color: "#ec4899" },
    rank_change: { icon: "trending-up", color: "#10b981" },
    achievement_unlocked: { icon: "ribbon", color: colors.primary },
    post_like: { icon: "heart", color: "#ef4444" },
    post_comment: { icon: "chatbubble", color: "#3b82f6" },
    post_rating: { icon: "star", color: "#f59e0b" },
  };

  const { lastNotification, reset, decrement } = useNotifications();
  const [items, setItems] = useState<Notif[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await notificationsApi.list({ limit: 50 });
      setItems(data.notifications);
      setUnread(data.unread_count);
    } catch {}
    setLoading(false);
  }, []);

  useFocusEffect(useCallback(() => { setLoading(true); load(); }, [load]));

  // When a notification arrives live while this screen is open, prepend it.
  useEffect(() => {
    if (!lastNotification) return;
    setItems((prev) =>
      prev.some((n) => n.id === lastNotification.id)
        ? prev
        : [{ ...lastNotification, is_read: false } as Notif, ...prev]
    );
    setUnread((u) => u + 1);
  }, [lastNotification?.id]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const markAllRead = async () => {
    setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
    setUnread(0);
    reset();
    try { await notificationsApi.markAllRead(); } catch {}
  };

  const onTap = async (n: Notif) => {
    if (!n.is_read) {
      setItems((prev) => prev.map((x) => x.id === n.id ? { ...x, is_read: true } : x));
      setUnread((u) => Math.max(0, u - 1));
      decrement();
      notificationsApi.markRead(n.id).catch(() => {});
    }
    // Route to a relevant surface where one exists.
    if (n.type === "achievement_unlocked") {
      router.push("/achievements");
    } else if (n.type === "rank_change") {
      router.push("/leaderboard");
    } else if (
      (n.type === "post_like" || n.type === "post_comment" || n.type === "post_rating") &&
      n.related_id
    ) {
      router.push(`/post/${n.related_id}` as never);
    }
  };

  return (
    <View style={s.container}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </TouchableOpacity>
        <Text style={s.headerTitle}>Bildirimler</Text>
        {unread > 0 ? (
          <TouchableOpacity onPress={markAllRead} hitSlop={8}>
            <Text style={s.markAll}>Tümünü oku</Text>
          </TouchableOpacity>
        ) : (
          <View style={{ width: 60 }} />
        )}
      </View>

      {loading ? (
        <ActivityIndicator color={colors.primary} style={{ marginTop: 60 }} />
      ) : (
        <FlatList
          data={items}
          keyExtractor={(n) => n.id}
          contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.primary} />}
          ListEmptyComponent={
            <View style={s.empty}>
              <Ionicons name="notifications-off-outline" size={40} color={colors.textMuted} />
              <Text style={s.emptyText}>Henüz bildirim yok.</Text>
            </View>
          }
          renderItem={({ item }) => {
            const meta = TYPE_META[item.type] ?? { icon: "notifications", color: colors.textMuted };
            return (
              <TouchableOpacity
                style={[s.row, !item.is_read && s.rowUnread]}
                onPress={() => onTap(item)}
                activeOpacity={0.7}
              >
                <View style={[s.iconWrap, { backgroundColor: meta.color + "22" }]}>
                  <Ionicons name={meta.icon} size={18} color={meta.color} />
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={s.title} numberOfLines={2}>{item.title}</Text>
                  {item.body ? <Text style={s.body} numberOfLines={1}>{item.body}</Text> : null}
                </View>
                <View style={s.rightCol}>
                  <Text style={s.time}>{relativeTime(item.created_at)}</Text>
                  {!item.is_read && <View style={s.dot} />}
                </View>
              </TouchableOpacity>
            );
          }}
        />
      )}
    </View>
  );
}

const getStyles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 16, paddingBottom: 14,
    backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  headerTitle: { color: colors.text, fontWeight: "800", fontSize: 20 },
  markAll: { color: colors.primary, fontWeight: "700", fontSize: 13, width: 60, textAlign: "right" },
  row: {
    flexDirection: "row", alignItems: "center", backgroundColor: colors.card,
    borderRadius: 12, padding: 12, marginBottom: 8, borderWidth: 1, borderColor: colors.border,
  },
  rowUnread: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.07) },
  iconWrap: {
    width: 38, height: 38, borderRadius: 19,
    justifyContent: "center", alignItems: "center", marginRight: 12,
  },
  title: { color: colors.text, fontWeight: "600", fontSize: 14, lineHeight: 19 },
  body: { color: colors.textMuted, fontSize: 12, marginTop: 2 },
  rightCol: { alignItems: "flex-end", marginLeft: 8 },
  time: { color: colors.textMuted, fontSize: 11 },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: colors.primary, marginTop: 6 },
  empty: { alignItems: "center", marginTop: 80 },
  emptyText: { color: colors.textMuted, fontSize: 14, marginTop: 12 },
});
