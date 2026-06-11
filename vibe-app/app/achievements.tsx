import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { achievementsApi } from "../src/services/api";
import { colorWithAlpha } from "../src/constants/config";
import { MotionAccent } from "../src/components/ui/MotionAccent";
import { useSettings } from "../src/context/SettingsContext";

type Achievement = {
  code: string;
  title: string;
  description: string;
  emoji: string;
  category: string;
  xp_reward: number;
  threshold: number;
  progress: number;
  unlocked: boolean;
  unlocked_at: string | null;
};

const CATEGORY_LABEL: Record<string, string> = {
  creator: "Üretici",
  competitor: "Yarışçı",
  social: "Sosyal",
  dedication: "Sadakat",
  progression: "İlerleme",
};

const CATEGORY_ORDER = ["creator", "competitor", "social", "dedication", "progression"];

function Badge({ a }: { a: Achievement }) {
  const { colors } = useSettings();
  const s = getStyles(colors);
  const pct = a.threshold > 0 ? Math.min(100, (a.progress / a.threshold) * 100) : 0;
  return (
    <View style={[s.card, a.unlocked ? s.cardUnlocked : s.cardLocked]}>
      <Text style={[s.emoji, !a.unlocked && s.emojiLocked]}>{a.unlocked ? a.emoji : "🔒"}</Text>
      <View style={{ flex: 1 }}>
        <Text style={[s.title, !a.unlocked && s.titleLocked]} numberOfLines={1}>{a.title}</Text>
        <Text style={s.desc} numberOfLines={1}>{a.description}</Text>
        {!a.unlocked && (
          <View style={s.barTrack}>
            <View style={[s.barFill, { width: `${pct}%` }]} />
          </View>
        )}
      </View>
      <View style={s.right}>
        {a.unlocked ? (
          <Ionicons name="checkmark-circle" size={22} color={colors.primary} />
        ) : (
          <Text style={s.progressText}>{a.progress}/{a.threshold}</Text>
        )}
        {a.xp_reward > 0 && <Text style={s.xp}>+{a.xp_reward} XP</Text>}
      </View>
    </View>
  );
}

export default function AchievementsScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const s = getStyles(colors);
  
  const [items, setItems] = useState<Achievement[]>([]);
  const [unlocked, setUnlocked] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await achievementsApi.mine();
      setItems(data.achievements);
      setUnlocked(data.unlocked_count);
      setTotal(data.total_count);
    } catch {}
    setLoading(false);
  }, []);

  useFocusEffect(useCallback(() => { setLoading(true); load(); }, [load]));

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  // Group by category, preserving the canonical order.
  const sections = CATEGORY_ORDER
    .map((cat) => ({ cat, data: items.filter((i) => i.category === cat) }))
    .filter((sec) => sec.data.length > 0);

  return (
    <View style={s.container}>
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </TouchableOpacity>
        <Text style={s.headerTitle}>🏅 Rozetler</Text>
        <View style={{ width: 26 }} />
      </View>

      {loading ? (
        <ActivityIndicator color={colors.primary} style={{ marginTop: 60 }} />
      ) : (
        <FlatList
          data={sections}
          keyExtractor={(sec) => sec.cat}
          contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.primary} />}
          ListHeaderComponent={
            <View style={s.summary}>
              <MotionAccent preset="pulse" size={92} style={s.summaryMotion} />
              <Text style={s.summaryBig}>{unlocked}<Text style={s.summaryMuted}>/{total}</Text></Text>
              <Text style={s.summaryLabel}>rozet açıldı</Text>
            </View>
          }
          renderItem={({ item: sec }) => (
            <View style={{ marginBottom: 18 }}>
              <Text style={s.sectionTitle}>{CATEGORY_LABEL[sec.cat] ?? sec.cat}</Text>
              {sec.data.map((a) => <Badge key={a.code} a={a} />)}
            </View>
          )}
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
  summary: { alignItems: "center", marginBottom: 20, minHeight: 96, justifyContent: "center" },
  summaryMotion: { position: "absolute", top: -2 },
  summaryBig: { color: colors.primary, fontWeight: "900", fontSize: 40 },
  summaryMuted: { color: colors.textMuted, fontWeight: "700", fontSize: 24 },
  summaryLabel: { color: colors.textMuted, fontSize: 13, marginTop: 2 },
  sectionTitle: { color: colors.textMuted, fontWeight: "800", fontSize: 12, textTransform: "uppercase", letterSpacing: 1, marginBottom: 8 },
  card: {
    flexDirection: "row", alignItems: "center", borderRadius: 12,
    padding: 12, marginBottom: 8, borderWidth: 1,
  },
  cardUnlocked: { backgroundColor: colorWithAlpha(colors.primary, 0.08), borderColor: colors.primary },
  cardLocked: { backgroundColor: colors.card, borderColor: colors.border },
  emoji: { fontSize: 28, width: 40, textAlign: "center" },
  emojiLocked: { opacity: 0.5 },
  title: { color: colors.text, fontWeight: "700", fontSize: 14 },
  titleLocked: { color: colors.textMuted },
  desc: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  barTrack: { height: 4, borderRadius: 2, backgroundColor: colors.border, marginTop: 6, overflow: "hidden" },
  barFill: { height: 4, borderRadius: 2, backgroundColor: colors.primary },
  right: { alignItems: "flex-end", marginLeft: 8 },
  progressText: { color: colors.textMuted, fontWeight: "700", fontSize: 12 },
  xp: { color: colors.primary, fontSize: 10, fontWeight: "700", marginTop: 2 },
});
