import React, { useCallback, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, TouchableOpacity,
  ActivityIndicator, RefreshControl, Alert,
} from "react-native";
import { useAuth } from "../../src/context/AuthContext";
import { postsApi } from "../../src/services/api";
import { COLORS } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect } from "expo-router";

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
  const date = new Date(post.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <View style={ph.card}>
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
    </View>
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
        <TouchableOpacity onPress={handleLogout}>
          <Ionicons name="log-out-outline" size={22} color={COLORS.textMuted} />
        </TouchableOpacity>
      </View>

      <FlatList
        data={posts}
        keyExtractor={(p) => p.id}
        renderItem={({ item }) => <PostHistoryCard post={item} />}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 40 }}
        ListHeaderComponent={
          <>
            <View style={ps.avatarRow}>
              <View style={ps.avatar}>
                <Text style={ps.avatarText}>{user?.username[0].toUpperCase()}</Text>
              </View>
              <View style={ps.userInfo}>
                <Text style={ps.username}>@{user?.username}</Text>
                {user?.bio ? <Text style={ps.bio}>{user.bio}</Text> : null}
                {user?.is_admin && <Text style={ps.adminBadge}>Admin</Text>}
              </View>
            </View>

            <View style={ps.statsRow}>
              <StatBadge label="Total Points" value={user?.total_points ?? 0} color={COLORS.primary} />
              <StatBadge label="Posts" value={posts.length} />
              <StatBadge label="Avg Rating" value={avgRating.toFixed(1)} color={COLORS.star} />
            </View>

            <View style={ps.statsRow}>
              <StatBadge label="Total Ratings" value={totalRatings} />
            </View>

            <Text style={ps.sectionTitle}>Post History</Text>

            {loading && <ActivityIndicator color={COLORS.primary} style={{ marginTop: 40 }} />}
          </>
        }
        ListEmptyComponent={
          !loading ? (
            <Text style={ps.empty}>No posts yet. Post your first outfit!</Text>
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
    paddingHorizontal: 6, paddingVertical: 2, alignSelf: "flex-start", marginTop: 4,
  },
  statsRow: { flexDirection: "row", marginBottom: 10 },
  sectionTitle: { color: COLORS.text, fontWeight: "700", fontSize: 16, marginTop: 8, marginBottom: 14 },
  empty: { color: COLORS.textMuted, textAlign: "center", marginTop: 40 },
});
