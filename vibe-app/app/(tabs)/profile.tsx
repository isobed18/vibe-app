import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl, Alert,
} from "react-native";
import { useAuth, RankTier } from "../../src/context/AuthContext";
import { postsApi } from "../../src/services/api";
import { COLORS } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { xp_to_next_level_client } from "../../src/utils/xpUtils";
import { WeekStreakBar } from "../../src/components/WeekStreakBar";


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
  const stars = Math.round(value);
  return (
    <View style={{ flexDirection: "row" }}>
      {[1, 2, 3, 4, 5].map((s) => (
        <Ionicons
          key={s}
          name={s <= stars ? "star" : "star-outline"}
          size={14}
          color={s <= stars ? COLORS.star : COLORS.textMuted}
          style={{ marginRight: 1 }}
        />
      ))}
    </View>
  );
}

function PostHistoryCard({ post }: { post: Post }) {
  const router = useRouter();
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

const ph = StyleSheet.create({
  card: {
    backgroundColor: COLORS.card, borderRadius: 14, padding: 14,
    marginBottom: 10, borderWidth: 1, borderColor: COLORS.border,
  },
  vibeBadge: {
    backgroundColor: "rgba(168,85,247,0.1)", borderRadius: 8,
    paddingHorizontal: 8, paddingVertical: 4, alignSelf: "flex-start", marginBottom: 8,
  },
  vibeText: { color: COLORS.primary, fontWeight: "600", fontSize: 12 },
  meta: { gap: 4 },
  date: { color: COLORS.textMuted, fontSize: 11 },
  ratingRow: { flexDirection: "row", alignItems: "center" },
  ratingText: { color: COLORS.textMuted, fontSize: 12 },
  vis: { color: COLORS.textMuted, fontSize: 11 },
});

function StatBadge({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <View style={sb.box}>
      <Text style={[sb.value, color ? { color } : {}]}>{value}</Text>
      <Text style={sb.label}>{label}</Text>
    </View>
  );
}

const sb = StyleSheet.create({
  box: {
    flex: 1, backgroundColor: COLORS.card, borderRadius: 14,
    padding: 16, alignItems: "center", marginHorizontal: 4,
    borderWidth: 1, borderColor: COLORS.border,
  },
  value: { color: COLORS.text, fontWeight: "800", fontSize: 22, marginBottom: 2 },
  label: { color: COLORS.textMuted, fontSize: 11, fontWeight: "600" },
});

export default function ProfileScreen() {
  const { user, logout, refresh: refreshUser } = useAuth();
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
        <View style={{ flexDirection: "row", alignItems: "center", gap: 18 }}>
          <TouchableOpacity onPress={() => router.push("/achievements")} hitSlop={8}>
            <Ionicons name="ribbon-outline" size={22} color={COLORS.star} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/leaderboard")} hitSlop={8}>
            <Ionicons name="trophy-outline" size={22} color={COLORS.star} />
          </TouchableOpacity>
          <TouchableOpacity onPress={handleLogout}>
            <Ionicons name="log-out-outline" size={22} color={COLORS.textMuted} />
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
                  {/* Streak badge */}
                  {(user?.current_streak ?? 0) > 0 && (
                    <View style={ps.streakBadge}>
                      <Text style={ps.streakText}>🔥 {user?.current_streak} gün</Text>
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
              <View style={ps.socialStat}>
                <Text style={ps.socialNum}>{user?.followers_count ?? 0}</Text>
                <Text style={ps.socialLabel}>Takipçi</Text>
              </View>
              <View style={ps.socialDivider} />
              <View style={ps.socialStat}>
                <Text style={ps.socialNum}>{user?.following_count ?? 0}</Text>
                <Text style={ps.socialLabel}>Takip</Text>
              </View>
              <View style={ps.socialDivider} />
              <View style={ps.socialStat}>
                <Text style={ps.socialNum}>{user?.rank_points ?? 0}</Text>
                <Text style={ps.socialLabel}>RP</Text>
              </View>
            </View>

            {/* Stats */}
            <View style={ps.statsRow}>
              <StatBadge label="Total Puan" value={user?.total_points ?? 0} color={COLORS.primary} />
              <StatBadge label="Post" value={posts.length} />
              <StatBadge label="Ort. Rating" value={avgRating.toFixed(1)} color={COLORS.star} />
            </View>
            <View style={ps.statsRow}>
              <StatBadge label="Toplam Rating" value={totalRatings} />
            </View>

            <Text style={ps.sectionTitle}>Post Geçmişi</Text>
            {loading && <ActivityIndicator color={COLORS.primary} style={{ marginTop: 40 }} />}
          </>
        }
        ListEmptyComponent={
          !loading ? (
            <Text style={ps.empty}>Henüz post yok. İlk outfitini paylaş!</Text>
          ) : null
        }
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor={COLORS.primary} />}
      />
    </View>
  );
}

const ps = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 52, paddingHorizontal: 20, paddingBottom: 14,
    backgroundColor: COLORS.surface, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 22 },
  avatarRow: { flexDirection: "row", alignItems: "center", paddingVertical: 20 },
  avatar: {
    width: 72, height: 72, borderRadius: 36,
    backgroundColor: COLORS.primary, justifyContent: "center", alignItems: "center", marginRight: 16,
  },
  avatarText: { color: "#fff", fontWeight: "800", fontSize: 28 },
  userInfo: { flex: 1 },
  username: { color: COLORS.text, fontWeight: "700", fontSize: 20 },
  bio: { color: COLORS.textMuted, fontSize: 13, marginTop: 4 },
  adminBadge: {
    color: COLORS.primary, fontSize: 11, fontWeight: "700",
    borderWidth: 1, borderColor: COLORS.primary, borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 2,
  },
  rankBadge: {
    borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2,
  },
  rankText: { fontSize: 11, fontWeight: "700" },
  levelBadge: {
    backgroundColor: COLORS.surface, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2,
    borderWidth: 1, borderColor: COLORS.border,
  },
  levelText: { color: COLORS.textMuted, fontSize: 11, fontWeight: "600" },
  streakBadge: {
    backgroundColor: "rgba(249,115,22,0.12)", borderRadius: 6,
    paddingHorizontal: 6, paddingVertical: 2,
    borderWidth: 1, borderColor: "#f97316",
  },
  streakText: { color: "#f97316", fontSize: 11, fontWeight: "700" },

  // XP bar
  xpContainer: { marginBottom: 14 },
  xpHeader: { flexDirection: "row", justifyContent: "space-between", marginBottom: 6 },
  xpLabel: { color: COLORS.text, fontWeight: "700", fontSize: 13 },
  xpNext: { color: COLORS.textMuted, fontSize: 12 },
  xpBar: {
    height: 8, backgroundColor: COLORS.border, borderRadius: 4, overflow: "hidden",
  },
  xpFill: {
    height: "100%", backgroundColor: COLORS.primary, borderRadius: 4,
  },

  // Social counts
  socialRow: {
    flexDirection: "row", alignItems: "center", justifyContent: "center",
    backgroundColor: COLORS.card, borderRadius: 14, padding: 14, marginBottom: 14,
    borderWidth: 1, borderColor: COLORS.border,
  },
  socialStat: { flex: 1, alignItems: "center" },
  socialNum: { color: COLORS.text, fontWeight: "800", fontSize: 20 },
  socialLabel: { color: COLORS.textMuted, fontSize: 11, marginTop: 2 },
  socialDivider: { width: 1, height: 32, backgroundColor: COLORS.border },

  statsRow: { flexDirection: "row", marginBottom: 10 },
  sectionTitle: { color: COLORS.text, fontWeight: "700", fontSize: 16, marginTop: 8, marginBottom: 14 },
  empty: { color: COLORS.textMuted, textAlign: "center", marginTop: 40 },
});
