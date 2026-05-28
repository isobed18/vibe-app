import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, Dimensions,
  ActivityIndicator, TouchableOpacity, RefreshControl,
} from "react-native";
import { useVideoPlayer, VideoView } from "expo-video";
import { postsApi, ratingsApi, vibesApi } from "../../src/services/api";
import { COLORS, normalizeMediaUrl } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect } from "expo-router";
import { useAuth } from "../../src/context/AuthContext";

const { height: SCREEN_HEIGHT } = Dimensions.get("window");

type Post = {
  id: string;
  username: string;
  vibe_prompt: string;
  vibe_emoji: string | null;
  video_url: string;
  caption: string | null;
  avg_rating: number;
  rating_count: number;
  vibe_match_score: number | null;
  user_rating: number | null;
  user_id: string;
};

function AutoVideo({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  return (
    <VideoView
      player={player}
      style={pc.video}
      contentFit="cover"
      nativeControls={false}
    />
  );
}

function StarRating({
  postId,
  current,
  onRated,
}: {
  postId: string;
  current: number | null;
  onRated: (s: number) => void;
}) {
  const [selected, setSelected] = useState(current);
  const [submitting, setSubmitting] = useState(false);

  const rate = async (score: number) => {
    if (selected !== null || submitting) return;
    try {
      setSubmitting(true);
      await ratingsApi.rate(postId, score);
      setSelected(score);
      onRated(score);
    } catch {}
    finally { setSubmitting(false); }
  };

  return (
    <View style={{ flexDirection: "row", justifyContent: "center", marginTop: 8 }}>
      {[1, 2, 3, 4, 5].map((s) => (
        <TouchableOpacity
          key={s}
          onPress={() => rate(s)}
          disabled={selected !== null || submitting}
        >
          <Ionicons
            name={selected !== null && s <= selected ? "star" : "star-outline"}
            size={30}
            color={selected !== null && s <= selected ? COLORS.star : COLORS.textMuted}
            style={{ marginHorizontal: 4 }}
          />
        </TouchableOpacity>
      ))}
    </View>
  );
}

function PostCard({ post, isVisible, currentUserId }: { post: Post; isVisible: boolean; currentUserId?: string }) {
  const [avgRating, setAvgRating] = useState(post.avg_rating);
  const [ratingCount, setRatingCount] = useState(post.rating_count);
  const videoUrl = normalizeMediaUrl(post.video_url) ?? post.video_url;

  const handleRated = (score: number) => {
    const n = ratingCount + 1;
    setAvgRating((avgRating * ratingCount + score) / n);
    setRatingCount(n);
  };

  return (
    <View style={pc.container}>
      {isVisible ? (
        <AutoVideo uri={videoUrl} />
      ) : (
        <View style={pc.videoPlaceholder}>
          <Ionicons name="play-circle-outline" size={56} color="rgba(255,255,255,0.72)" />
        </View>
      )}

      <View style={pc.overlay}>
        <View style={pc.userRow}>
          <View style={pc.avatar}>
            <Text style={pc.avatarText}>{post.username[0].toUpperCase()}</Text>
          </View>
          <View style={{ flex: 1 }}>
            <Text style={pc.username}>@{post.username}</Text>
            <Text style={pc.vibeTag}>{post.vibe_emoji} {post.vibe_prompt}</Text>
          </View>
          {post.vibe_match_score !== null && (
            <View style={pc.matchBadge}>
              <Text style={pc.matchText}>{Math.round(post.vibe_match_score)}% match</Text>
            </View>
          )}
        </View>

        {post.caption ? <Text style={pc.caption}>{post.caption}</Text> : null}

        <View style={pc.ratingBox}>
          <Text style={pc.ratingInfo}>
            ★ {avgRating.toFixed(1)} · {ratingCount} ratings
          </Text>
          {post.user_id === currentUserId ? (
            <Text style={{ color: COLORS.textMuted, fontSize: 12 }}>
              Your post is visible in the feed.
            </Text>
          ) : post.user_rating === null ? (
            <>
              <Text style={{ color: COLORS.textMuted, fontSize: 12 }}>Rate this fit</Text>
              <StarRating postId={post.id} current={null} onRated={handleRated} />
            </>
          ) : (
            <Text style={{ color: COLORS.star, fontSize: 14, fontWeight: "600" }}>
              You rated {post.user_rating} ★
            </Text>
          )}
        </View>
      </View>
    </View>
  );
}

const pc = StyleSheet.create({
  container: { height: SCREEN_HEIGHT, backgroundColor: "#000" },
  video: { ...StyleSheet.absoluteFillObject },
  videoPlaceholder: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "#050505",
    alignItems: "center",
    justifyContent: "center",
  },
  overlay: { position: "absolute", bottom: 80, left: 0, right: 0, paddingHorizontal: 16 },
  userRow: { flexDirection: "row", alignItems: "center", marginBottom: 8 },
  avatar: {
    width: 40, height: 40, borderRadius: 20, backgroundColor: COLORS.primary,
    justifyContent: "center", alignItems: "center", marginRight: 10,
  },
  avatarText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  username: { color: "#fff", fontWeight: "700", fontSize: 15 },
  vibeTag: { color: COLORS.primary, fontSize: 12, fontWeight: "600" },
  matchBadge: {
    backgroundColor: "rgba(168,85,247,0.3)", borderRadius: 20,
    paddingHorizontal: 10, paddingVertical: 4, borderWidth: 1, borderColor: COLORS.primary,
  },
  matchText: { color: COLORS.primary, fontSize: 11, fontWeight: "700" },
  caption: { color: "#fff", fontSize: 14, marginBottom: 8 },
  ratingBox: {
    backgroundColor: "rgba(0,0,0,0.65)", borderRadius: 16, padding: 14, alignItems: "center",
  },
  ratingInfo: { color: COLORS.text, fontSize: 13, marginBottom: 6 },
});

export default function FeedScreen() {
  const { user } = useAuth();
  const [feedTab, setFeedTab] = useState<"discover" | "following">("discover");
  const [posts, setPosts] = useState<Post[]>([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [vibe, setVibe] = useState<{
    prompt_text: string; emoji: string | null; hours_remaining: number | null;
  } | null>(null);
  const [visibleIndex, setVisibleIndex] = useState(0);

  const fetchVibe = async () => {
    try { const { data } = await vibesApi.current(); setVibe(data); } catch {}
  };

  const fetchPosts = async (p = 1, reset = false, tab = feedTab) => {
    if (loading) return;
    setLoading(true);
    try {
      const { data } = await postsApi.feed({
        page: p,
        limit: 5,
        following: tab === "following",
        include_own: tab === "discover",
      });
      setPosts((prev) => reset ? data.posts : [...prev, ...data.posts]);
      setHasMore(data.has_more);
      setPage(p);
    } catch {}
    setLoading(false);
  };

  const refresh = async () => {
    setRefreshing(true);
    await fetchVibe();
    await fetchPosts(1, true, feedTab);
    setRefreshing(false);
  };

  useFocusEffect(useCallback(() => { fetchVibe(); fetchPosts(1, true, feedTab); }, [feedTab]));

  const switchTab = (tab: "discover" | "following") => {
    if (tab === feedTab) return;
    setFeedTab(tab);
    setPosts([]);
    setPage(1);
    setHasMore(true);
  };

  const onViewableItemsChanged = useRef(({ viewableItems }: any) => {
    if (viewableItems.length > 0) setVisibleIndex(viewableItems[0].index);
  });

  return (
    <View style={s.container}>
      {/* Feed tabs */}
      <View style={s.tabBar}>
        <TouchableOpacity
          style={[s.tab, feedTab === "discover" && s.tabActive]}
          onPress={() => switchTab("discover")}
        >
          <Text style={[s.tabText, feedTab === "discover" && s.tabTextActive]}>Keşfet</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[s.tab, feedTab === "following" && s.tabActive]}
          onPress={() => switchTab("following")}
        >
          <Text style={[s.tabText, feedTab === "following" && s.tabTextActive]}>Takip Edilenler</Text>
        </TouchableOpacity>
      </View>

      {vibe && (
        <View style={s.vibeBanner}>
          <Text style={s.vibeText}>
            {vibe.emoji} Bu haftanın vibesi:{" "}
            <Text style={s.vibePrompt}>{vibe.prompt_text}</Text>
          </Text>
          {vibe.hours_remaining !== null && (
            <Text style={s.vibeTime}>{Math.round(vibe.hours_remaining)}s kaldı</Text>
          )}
        </View>
      )}

      {posts.length === 0 && !loading ? (
        <View style={s.empty}>
          <Text style={s.emptyTitle}>
            {feedTab === "following" ? "Henüz post yok." : "Henüz post bulunmuyor."}
          </Text>
          <Text style={s.emptySub}>
            {feedTab === "following"
              ? "Takip ettiğin kişiler post yükledikçe burada görünür."
              : "Vibe başladığında postlar gelecek!"}
          </Text>
        </View>
      ) : (
        <FlatList
          data={posts}
          keyExtractor={(p) => p.id}
          renderItem={({ item, index }) => (
            <PostCard post={item} isVisible={index === visibleIndex} currentUserId={user?.id} />
          )}
          pagingEnabled
          initialNumToRender={1}
          maxToRenderPerBatch={1}
          windowSize={2}
          removeClippedSubviews
          showsVerticalScrollIndicator={false}
          onViewableItemsChanged={onViewableItemsChanged.current}
          viewabilityConfig={{ itemVisiblePercentThreshold: 60 }}
          onEndReached={() => hasMore && fetchPosts(page + 1)}
          onEndReachedThreshold={0.3}
          ListFooterComponent={loading
            ? <ActivityIndicator color={COLORS.primary} style={{ padding: 20 }} />
            : null}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={COLORS.primary} />
          }
        />
      )}
    </View>
  );
}

const s = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#000" },
  tabBar: {
    flexDirection: "row",
    paddingTop: 52,
    backgroundColor: "rgba(0,0,0,0.8)",
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  tab: {
    flex: 1, paddingVertical: 12, alignItems: "center",
  },
  tabActive: {
    borderBottomWidth: 2,
    borderBottomColor: COLORS.primary,
  },
  tabText: { color: COLORS.textMuted, fontWeight: "600", fontSize: 14 },
  tabTextActive: { color: COLORS.primary },
  vibeBanner: {
    backgroundColor: "rgba(168,85,247,0.15)", borderBottomWidth: 1,
    borderBottomColor: COLORS.primary, padding: 10, alignItems: "center",
  },
  vibeText: { color: COLORS.text, fontSize: 13 },
  vibePrompt: { color: COLORS.primary, fontWeight: "700" },
  vibeTime: { color: COLORS.textMuted, fontSize: 11, marginTop: 2 },
  empty: { flex: 1, justifyContent: "center", alignItems: "center", padding: 32 },
  emptyTitle: { color: COLORS.text, fontSize: 18, fontWeight: "700", textAlign: "center" },
  emptySub: { color: COLORS.textMuted, fontSize: 14, marginTop: 6, textAlign: "center" },
});
