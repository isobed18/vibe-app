import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { leaderboardApi } from "../src/services/api";
import { colorWithAlpha } from "../src/constants/config";
import { useSettings } from "../src/context/SettingsContext";

type Entry = {
  rank: number;
  id: string;
  username: string;
  avatar_url: string | null;
  level: number;
  rank_tier: string;
  rank_points: number;
  xp: number;
  current_streak: number;
  is_me: boolean;
  score: number;
};

type Metric = "rank_points" | "xp";

const RANK_EMOJI: Record<string, string> = {
  iron: "🔩", bronze: "🥉", silver: "🥈", gold: "🥇", platinum: "💎", diamond: "👑",
};

function medal(rank: number): string {
  if (rank === 1) return "🥇";
  if (rank === 2) return "🥈";
  if (rank === 3) return "🥉";
  return `${rank}`;
}

function Row({ entry, metric }: { entry: Entry; metric: Metric }) {
  const { colors } = useSettings();
  const lb = getStyles(colors);
  const score = metric === "rank_points" ? entry.rank_points : entry.xp;
  return (
    <View style={[lb.row, entry.is_me && lb.rowMe]}>
      <Text style={[lb.rank, entry.rank <= 3 && lb.rankTop]}>{medal(entry.rank)}</Text>
      <View style={lb.avatar}>
        <Text style={lb.avatarText}>{entry.username[0]?.toUpperCase()}</Text>
      </View>
      <View style={{ flex: 1 }}>
        <Text style={lb.username} numberOfLines={1}>
          @{entry.username} {entry.is_me ? "(sen)" : ""}
        </Text>
        <Text style={lb.sub}>
          {RANK_EMOJI[entry.rank_tier] ?? ""} {entry.rank_tier} · Lv {entry.level}
          {entry.current_streak > 0 ? `  🔥${entry.current_streak}` : ""}
        </Text>
      </View>
      <Text style={lb.score}>
        {score}
        <Text style={lb.scoreUnit}>{metric === "rank_points" ? " RP" : " XP"}</Text>
      </Text>
    </View>
  );
}

export default function LeaderboardScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const lb = getStyles(colors);

  const [metric, setMetric] = useState<Metric>("rank_points");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [me, setMe] = useState<Entry | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async (m: Metric) => {
    try {
      const { data } = await leaderboardApi.top(m, 50);
      setEntries(data.entries);
      setMe(data.me);
    } catch {}
    setLoading(false);
  }, []);

  useFocusEffect(useCallback(() => { setLoading(true); load(metric); }, [metric]));

  const onRefresh = async () => {
    setRefreshing(true);
    await load(metric);
    setRefreshing(false);
  };

  // Show the caller's own standing as a pinned footer if they're outside the top list.
  const meInList = me && entries.some((e) => e.id === me.id);

  return (
    <View style={lb.container}>
      <View style={lb.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </TouchableOpacity>
        <Text style={lb.title}>🏆 Sıralama</Text>
        <View style={{ width: 26 }} />
      </View>

      {/* Metric toggle */}
      <View style={lb.toggle}>
        {(["rank_points", "xp"] as Metric[]).map((m) => (
          <TouchableOpacity
            key={m}
            style={[lb.toggleBtn, metric === m && lb.toggleBtnActive]}
            onPress={() => setMetric(m)}
          >
            <Text style={[lb.toggleText, metric === m && lb.toggleTextActive]}>
              {m === "rank_points" ? "Rank (RP)" : "Seviye (XP)"}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {loading ? (
        <ActivityIndicator color={colors.primary} style={{ marginTop: 60 }} />
      ) : (
        <FlatList
          data={entries}
          keyExtractor={(e) => e.id}
          renderItem={({ item }) => <Row entry={item} metric={metric} />}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 40 }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.primary} />}
          ListEmptyComponent={<Text style={lb.empty}>Henüz sıralama yok.</Text>}
        />
      )}

      {/* Pinned own-rank bar when outside the visible top list */}
      {!loading && me && !meInList && (
        <View style={lb.pinned}>
          <Row entry={me} metric={metric} />
        </View>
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
  title: { color: colors.text, fontWeight: "800", fontSize: 20 },
  toggle: {
    flexDirection: "row", margin: 16, backgroundColor: colors.card,
    borderRadius: 12, padding: 4, borderWidth: 1, borderColor: colors.border,
  },
  toggleBtn: { flex: 1, paddingVertical: 8, borderRadius: 9, alignItems: "center" },
  toggleBtnActive: { backgroundColor: colors.primary },
  toggleText: { color: colors.textMuted, fontWeight: "700", fontSize: 13 },
  toggleTextActive: { color: "#fff" },
  row: {
    flexDirection: "row", alignItems: "center", backgroundColor: colors.card,
    borderRadius: 12, padding: 12, marginBottom: 8,
    borderWidth: 1, borderColor: colors.border,
  },
  rowMe: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.08) },
  rank: { width: 34, textAlign: "center", color: colors.textMuted, fontWeight: "800", fontSize: 15 },
  rankTop: { fontSize: 20 },
  avatar: {
    width: 40, height: 40, borderRadius: 20, backgroundColor: colors.primary,
    justifyContent: "center", alignItems: "center", marginHorizontal: 10,
  },
  avatarText: { color: "#fff", fontWeight: "800", fontSize: 16 },
  username: { color: colors.text, fontWeight: "700", fontSize: 14 },
  sub: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  score: { color: colors.text, fontWeight: "800", fontSize: 16 },
  scoreUnit: { color: colors.textMuted, fontSize: 11, fontWeight: "600" },
  empty: { color: colors.textMuted, textAlign: "center", marginTop: 40 },
  pinned: {
    paddingHorizontal: 16, paddingTop: 8, paddingBottom: 24,
    borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface,
  },
});
