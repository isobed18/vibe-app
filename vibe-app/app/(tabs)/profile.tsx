import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl, Alert,
} from "react-native";
import { useAuth, RankTier } from "../../src/context/AuthContext";
import { postsApi } from "../../src/services/api";
import { colorWithAlpha } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { xp_to_next_level_client } from "../../src/utils/xpUtils";
import { WeekStreakBar } from "../../src/components/WeekStreakBar";
import { useSettings } from "../../src/context/SettingsContext";

// Rank display helpers
const RANK_EMOJI: Record<RankTier, string> = {
  iron: "🔩", bronze: "🥉", silver: "🥈",
  gold: "🥇", platinum: "💎", diamond: "👑",
};
const RANK_COLOR: Record<RankTier, string> = {
  iron: "#9ca3af", bronze: "#b45309", silver: "#9ca3af",
  gold: "#f59e0b", platinum: "#a78bfa", diamond: "#38bdf8",
};

type Post = {
  id: string;
  vibe_prompt: string;
  vibe_emoji: string | null;
  thumbnail_url: string | null;
  avg_rating: number;
  rating_count: number;
  visibility: string;
  created_at: string;
};

function RatingBar({ value }: { value: number }) {
  const { colors } = useSettings();
  const stars = Math.round(value);
  return (
    <View style={{ flexDirection: "row" }}>
      {[1, 2, 3, 4, 5].map((s) => (
        <Ionicons
          key={s}
          name={s <= stars ? "star" : "star-outline"}
          size={14}
          color={s <= stars ? colors.star : colors.textMuted}
          style={{ marginRight: 1 }}
        />
      ))}
    </View>
  );
}

function PostHistoryCard({ post }: { post: Post }) {
  const router = useRouter();
  const { colors } = useSettings();
  const ph = getStylesPh(colors);
  const date = new Date(post.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <TouchableOpacity style={ph.card} onPress={() => router.push(`/post/${post.id}`)}>
      <View style={ph.vibeBadge}>
        <Text style={ph.vibeText}>{post.vibe_emoji} {post.vibe_prompt}</Text>
      </View>
      <View style={ph.meta}>
        <Text style={ph.date}>{date}</Text>
        <View style={ph.ratingRow}>
          <RatingBar value={post.avg_rating} />
          <Text style={ph.ratingText}> {post.avg_rating.toFixed(1)} · {post.rating_count} ratings</Text>
        </View>
        <Text style={ph.vis}>{post.visibility === "public" ? "🌐 Public" : "🔒 League only"}</Text>
      </View>
    </TouchableOpacity>
  );
}

const getStylesPh = (colors: any) => StyleSheet.create({
  card: {
    backgroundColor: colors.card, borderRadius: 14, padding: 14,
    marginBottom: 10, borderWidth: 1, borderColor: colors.border,
  },
  vibeBadge: {
    backgroundColor: colorWithAlpha(colors.primary, 0.1), borderRadius: 8,
    paddingHorizontal: 8, paddingVertical: 4, alignSelf: "flex-start", marginBottom: 8,
  },
  vibeText: { color: colors.primary, fontWeight: "600", fontSize: 12 },
  meta: { gap: 4 },
  date: { color: colors.textMuted, fontSize: 11 },
  ratingRow: { flexDirection: "row", alignItems: "center" },
  ratingText: { color: colors.textMuted, fontSize: 12 },
  vis: { color: colors.textMuted, fontSize: 11 },
});

function StatBadge({ label, value, color }: { label: string; value: string | number; color?: string }) {
  const { colors } = useSettings();
  const sb = getStylesSb(colors);
  return (
    <View style={sb.box}>
      <Text style={[sb.value, color ? { color } : {}]}>{value}</Text>
      <Text style={sb.label}>{label}</Text>
    </View>
  );
}

const getStylesSb = (colors: any) => StyleSheet.create({
  box: {
    flex: 1, backgroundColor: colors.card, borderRadius: 14,
    padding: 16, alignItems: "center", marginHorizontal: 4,
    borderWidth: 1, borderColor: colors.border,
  },
  value: { color: colors.text, fontWeight: "800", fontSize: 22, marginBottom: 2 },
  label: { color: colors.textMuted, fontSize: 11, fontWeight: "600" },
});

export default function ProfileScreen() {
  const { user, logout, refresh: refreshUser } = useAuth();
  const { colors } = useSettings();
  const ps = getStylesPs(colors);
  const router = useRouter();
  const [posts, setPosts] = useState<Post[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = async () => {
    try {
      const { data } = await postsApi.mine();
      setPosts(data);
    } catch {}
    setLoading(false);
  };

  useFocusEffect(useCallback(() => { load(); refreshUser(); }, []));

  const handleRefresh = async () => {
    setRefreshing(true);
    await Promise.all([load(), refreshUser()]);
    setRefreshing(false);
  };

  const handleLogout = () => {
    Alert.alert("Log out", "Are you sure?", [
      { text: "Cancel", style: "cancel" },
      { text: "Log out", style: "destructive", onPress: logout },
    ]);
  };

  const totalRatings = posts.reduce((s, p) => s + p.rating_count, 0);
  const avgRating = posts.length > 0
    ? posts.reduce((s, p) => s + p.avg_rating, 0) / posts.length
    : 0;

  return (
    <View style={ps.container}>
      <View style={ps.header}>
        <Text style={ps.title}>Profile</Text>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 16 }}>
          <TouchableOpacity onPress={() => router.push("/notifications")} hitSlop={8}>
            <Ionicons name="notifications-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/settings")} hitSlop={8}>
            <Ionicons name="settings-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/achievements")} hitSlop={8}>
            <Ionicons name="ribbon-outline" size={22} color={colors.star} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/leaderboard")} hitSlop={8}>
            <Ionicons name="trophy-outline" size={22} color={colors.star} />
          </TouchableOpacity>
          <TouchableOpacity onPress={handleLogout}>
            <Ionicons name="log-out-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
        </View>
      </View>

      <FlatList
        data={posts}
        keyExtractor={(p) => p.id}
        renderItem={({ item }) => <PostHistoryCard post={item} />}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 40 }}
        ListHeaderComponent={
          <>
            {/* Avatar + user info */}
            <View style={ps.avatarRow}>
              <View style={ps.avatar}>
                <Text style={ps.avatarText}>{user?.username[0].toUpperCase()}</Text>
              </View>
              <View style={ps.userInfo}>
                <Text style={ps.username}>@{user?.username}</Text>
                {user?.bio ? <Text style={ps.bio}>{user.bio}</Text> : null}
                <View style={{ flexDirection: "row", gap: 6, marginTop: 4, flexWrap: "wrap" }}>
                  {user?.is_admin && <Text style={ps.adminBadge}>Admin</Text>}
                  {/* Rank badge */}
                  {user?.rank_tier && (
                    <View style={[ps.rankBadge, { borderColor: RANK_COLOR[user.rank_tier] }]}>
                      <Text style={[ps.rankText, { color: RANK_COLOR[user.rank_tier] }]}>
                        {RANK_EMOJI[user.rank_tier]} {user.rank_tier.charAt(0).toUpperCase() + user.rank_tier.slice(1)}
                      </Text>
                    </View>
                  )}
                  {/* Level badge */}
                  <View style={ps.levelBadge}>
                    <Text style={ps.levelText}>Lv {user?.level ?? 1}</Text>
                  </View>
                  {/* Sharing (Post) Streak */}
                  {(user?.post_streak ?? 0) > 0 && (
                    <View style={ps.streakBadge}>
                      <Text style={ps.streakText}>🔥 {user?.post_streak} gün paylaşım</Text>
                    </View>
                  )}
                  {/* Battle Streak */}
                  {(user?.battle_streak ?? 0) > 0 && (
                    <View style={ps.battleStreakBadge}>
                      <Text style={ps.battleStreakText}>⚔️ {user?.battle_streak} gün düello</Text>
                    </View>
                  )}
                </View>
              </View>
            </View>

            {/* XP Progress Bar */}
            {user && (() => {
              const xpInfo = xp_to_next_level_client(user.xp);
              return (
                <View style={ps.xpContainer}>
                  <View style={ps.xpHeader}>
                    <Text style={ps.xpLabel}>{user.xp} XP</Text>
                    {xpInfo.nextLevel && (
                      <Text style={ps.xpNext}>Lv {xpInfo.nextLevel} için {xpInfo.xpNeeded} XP daha</Text>
                    )}
                  </View>
                  <View style={ps.xpBar}>
                    <View style={[ps.xpFill, { width: `${xpInfo.progressPct}%` as any }]} />
                  </View>
                </View>
              );
            })()}

            {/* Weekly outfit-post streak — 7 fire icons */}
            <WeekStreakBar />

            {/* Followers / Following */}
            <View style={ps.socialRow}>
              <TouchableOpacity
                style={ps.socialStat}
                onPress={() => router.push("/friends?tab=followers")}
              >
                <Text style={ps.socialNum}>{user?.followers_count ?? 0}</Text>
                <Text style={ps.socialLabel}>Takipçi</Text>
              </TouchableOpacity>
              <View style={ps.socialDivider} />
              <TouchableOpacity
                style={ps.socialStat}
                onPress={() => router.push("/friends?tab=following")}
              >
                <Text style={ps.socialNum}>{user?.following_count ?? 0}</Text>
                <Text style={ps.socialLabel}>Takip</Text>
              </TouchableOpacity>
              <View style={ps.socialDivider} />
              <View style={ps.socialStat}>
                <Text style={ps.socialNum}>{user?.rank_points ?? 0}</Text>
                <Text style={ps.socialLabel}>RP</Text>
              </View>
            </View>

            {/* Stats */}
            <View style={ps.statsRow}>
              <StatBadge label="Total Puan" value={user?.total_points ?? 0} color={colors.primary} />
              <StatBadge label="Post" value={posts.length} />
              <StatBadge label="Ort. Rating" value={avgRating.toFixed(1)} color={colors.star} />
            </View>
            <View style={ps.statsRow}>
              <StatBadge label="Toplam Rating" value={totalRatings} />
            </View>

            <Text style={ps.sectionTitle}>Post Geçmişi</Text>
            {loading && <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />}
          </>
        }
        ListEmptyComponent={
          !loading ? (
            <Text style={ps.empty}>Henüz post yok. İlk outfitini paylaş!</Text>
          ) : null
        }
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor={colors.primary} />}
      />
    </View>
  );
}

const getStylesPs = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 20, paddingBottom: 14,
    backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "800", fontSize: 22 },
  avatarRow: { flexDirection: "row", alignItems: "center", paddingVertical: 20 },
  avatar: {
    width: 72, height: 72, borderRadius: 36,
    backgroundColor: colors.primary, justifyContent: "center", alignItems: "center", marginRight: 16,
  },
  avatarText: { color: "#fff", fontWeight: "800", fontSize: 28 },
  userInfo: { flex: 1 },
  username: { color: colors.text, fontWeight: "700", fontSize: 20 },
  bio: { color: colors.textMuted, fontSize: 13, marginTop: 4 },
  adminBadge: {
    color: colors.primary, fontSize: 11, fontWeight: "700",
    borderWidth: 1, borderColor: colors.primary, borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 2,
  },
  rankBadge: {
    borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2,
  },
  rankText: { fontSize: 11, fontWeight: "700" },
  levelBadge: {
    backgroundColor: colors.surface, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2,
    borderWidth: 1, borderColor: colors.border,
  },
  levelText: { color: colors.textMuted, fontSize: 11, fontWeight: "600" },
  streakBadge: {
    backgroundColor: "rgba(249,115,22,0.12)", borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 2,
    borderWidth: 1, borderColor: "#f97316",
  },
  streakText: { color: "#f97316", fontSize: 11, fontWeight: "700" },
  battleStreakBadge: {
    backgroundColor: "rgba(244,114,182,0.12)", borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 2,
    borderWidth: 1, borderColor: colors.accentAlt,
  },
  battleStreakText: { color: colors.accentAlt, fontSize: 11, fontWeight: "700" },

  // XP bar
  xpContainer: { marginBottom: 14 },
  xpHeader: { flexDirection: "row", justifyContent: "space-between", marginBottom: 6 },
  xpLabel: { color: colors.text, fontWeight: "700", fontSize: 13 },
  xpNext: { color: colors.textMuted, fontSize: 12 },
  xpBar: {
    height: 8, backgroundColor: colors.border, borderRadius: 4, overflow: "hidden",
  },
  xpFill: {
    height: "100%", backgroundColor: colors.primary, borderRadius: 4,
  },

  // Social counts
  socialRow: {
    flexDirection: "row", alignItems: "center", justifyContent: "center",
    backgroundColor: colors.card, borderRadius: 14, padding: 14, marginBottom: 14,
    borderWidth: 1, borderColor: colors.border,
  },
  socialStat: { flex: 1, alignItems: "center" },
  socialNum: { color: colors.text, fontWeight: "800", fontSize: 20 },
  socialLabel: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  socialDivider: { width: 1, height: 32, backgroundColor: colors.border },

  statsRow: { flexDirection: "row", marginBottom: 10 },
  sectionTitle: { color: colors.text, fontWeight: "700", fontSize: 16, marginTop: 8, marginBottom: 14 },
  empty: { color: colors.textMuted, textAlign: "center", marginTop: 40 },
});
