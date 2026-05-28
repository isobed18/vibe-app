/**
 * Battle Feed screen.
 * Shows head-to-head matchup cards — two videos side by side (vertically stacked
 * on mobile), each with their own 5-star rating widget.
 */

import React, { useEffect, useRef, useState, useCallback } from "react";
import {
  View,
  Text,
  ScrollView,
  StyleSheet,
  RefreshControl,
  TouchableOpacity,
  ActivityIndicator,
  Dimensions,
  Animated,
} from "react-native";
import { useFocusEffect, router } from "expo-router";
import { VideoView, useVideoPlayer } from "expo-video";
import * as Haptics from "expo-haptics";
import { COLORS, normalizeMediaUrl } from "../../src/constants/config";
import { battlesApi, ratingsApi } from "../../src/services/api";
import { useLeagueSocket } from "../../src/context/SocketContext";

const { width: SW } = Dimensions.get("window");

// ── Types ─────────────────────────────────────────────────────────────────

type BattlePost = {
  id: string;
  user_id: string;
  username: string;
  avatar_url: string | null;
  video_url: string;
  thumbnail_url: string | null;
  caption: string | null;
  avg_rating: number;
  rating_count: number;
  vibe_match_score: number | null;
  user_rating: number | null;
};

type Battle = {
  matchup_id: string;
  league_id: string;
  league_name: string | null;
  vibe_id: string;
  vibe_prompt: string | null;
  vibe_emoji: string | null;
  status: string;
  challenger_post: BattlePost | null;
  opponent_post: BattlePost | null;
  winner_id: string | null;
  resolved_at: string | null;
};

function AutoVideo({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  return <VideoView player={player} style={styles.video} contentFit="cover" />;
}

// ── Star Rating ────────────────────────────────────────────────────────────

function StarRating({
  postId,
  initialRating,
  onRated,
}: {
  postId: string;
  initialRating: number | null;
  onRated: (postId: string, score: number, newAvg: number, count: number) => void;
}) {
  const [selected, setSelected] = useState<number | null>(initialRating);
  const [submitting, setSubmitting] = useState(false);

  const handleRate = async (score: number) => {
    if (selected !== null || submitting) return;
    setSelected(score);
    setSubmitting(true);
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    try {
      await ratingsApi.rate(postId, score);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      onRated(postId, score, 0, 0);
    } catch {
      setSelected(null);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <View style={styles.stars}>
      {[1, 2, 3, 4, 5].map((s) => (
        <TouchableOpacity
          key={s}
          onPress={() => handleRate(s)}
          disabled={selected !== null || submitting}
        >
          <Text style={[styles.star, selected !== null && s <= selected && styles.starFilled]}>
            ★
          </Text>
        </TouchableOpacity>
      ))}
    </View>
  );
}

// ── Battle Post Card ───────────────────────────────────────────────────────

function WinnerBadge() {
  const scale = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    const pulse = Animated.loop(
      Animated.sequence([
        Animated.timing(scale, { toValue: 1.12, duration: 600, useNativeDriver: true }),
        Animated.timing(scale, { toValue: 1.0, duration: 600, useNativeDriver: true }),
      ])
    );
    pulse.start();
    return () => pulse.stop();
  }, []);

  return (
    <Animated.View style={[styles.winnerBadge, { transform: [{ scale }] }]}>
      <Text style={styles.winnerBadgeText}>🏆 KAZANAN</Text>
    </Animated.View>
  );
}

function BattlePostCard({
  post,
  isWinner,
  isLoser,
  isActive,
  onActivate,
  onRated,
}: {
  post: BattlePost;
  isWinner: boolean;
  isLoser: boolean;
  isActive: boolean;
  onActivate: () => void;
  onRated: (postId: string, score: number, newAvg: number, count: number) => void;
}) {
  const videoUrl = normalizeMediaUrl(post.video_url) ?? post.video_url;

  return (
    <View style={[styles.postCard, isWinner && styles.winnerCard, isLoser && styles.loserCard]}>
      {/* Video */}
      <TouchableOpacity style={styles.videoWrap} activeOpacity={0.9} onPress={onActivate}>
        {isActive ? (
          <AutoVideo uri={videoUrl} />
        ) : (
          <View style={styles.videoPlaceholder}>
            <Text style={styles.playIcon}>▶</Text>
            <Text style={styles.playText}>Oynat</Text>
          </View>
        )}
        {isWinner && <WinnerBadge />}
      </TouchableOpacity>

      {/* User info */}
      <View style={styles.postInfo}>
        <View style={styles.userRow}>
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{post.username[0].toUpperCase()}</Text>
          </View>
          <View>
            <Text style={styles.username}>@{post.username}</Text>
            {post.caption && (
              <Text style={styles.caption} numberOfLines={1}>{post.caption}</Text>
            )}
          </View>
        </View>

        {/* Rating info */}
        <View style={styles.ratingRow}>
          <Text style={styles.avgRating}>
            {post.avg_rating > 0 ? `⭐ ${post.avg_rating.toFixed(1)}` : "—"}
          </Text>
          <Text style={styles.ratingCount}>{post.rating_count} oy</Text>
          {post.vibe_match_score !== null && (
            <Text style={styles.vibeScore}>🎯 {Math.round(post.vibe_match_score)}</Text>
          )}
        </View>

        {/* Rating widget */}
        <StarRating
          postId={post.id}
          initialRating={post.user_rating}
          onRated={onRated}
        />
      </View>
    </View>
  );
}

// ── Battle Card ────────────────────────────────────────────────────────────

function BattleCard({
  battle,
  onRated,
}: {
  battle: Battle;
  onRated: (postId: string, score: number) => void;
}) {
  const isResolved = battle.status === "resolved";
  const firstPostId = battle.challenger_post?.id ?? battle.opponent_post?.id ?? null;
  const [activePostId, setActivePostId] = useState<string | null>(firstPostId);

  const handleRated = (postId: string, score: number) => {
    onRated(postId, score);
  };

  return (
    <View style={styles.battleCard}>
      {/* Header */}
      <View style={styles.battleHeader}>
        <Text style={styles.leagueName}>{battle.league_name ?? "Lig"}</Text>
        <View style={styles.vibeBadge}>
          <Text style={styles.vibeEmoji}>{battle.vibe_emoji ?? "🎨"}</Text>
          <Text style={styles.vibePrompt} numberOfLines={1}>
            {battle.vibe_prompt ?? "Vibe"}
          </Text>
        </View>
        <View style={[styles.statusBadge, isResolved && styles.statusResolved]}>
          <Text style={styles.statusText}>
            {isResolved ? "✅ Bitti" : "⚔️ Aktif"}
          </Text>
        </View>
      </View>

      {/* VS divider */}
      <Text style={styles.vsDivider}>⚔️ VS ⚔️</Text>

      {/* Two posts */}
      <View style={styles.postsContainer}>
        {battle.challenger_post ? (
          <BattlePostCard
            post={battle.challenger_post}
            isWinner={isResolved && battle.winner_id === battle.challenger_post.user_id}
            isLoser={isResolved && battle.winner_id !== null && battle.winner_id !== battle.challenger_post.user_id}
            isActive={activePostId === battle.challenger_post.id}
            onActivate={() => setActivePostId(battle.challenger_post?.id ?? null)}
            onRated={handleRated}
          />
        ) : (
          <View style={styles.noPostCard}>
            <Text style={styles.noPostText}>Video bekleniyor…</Text>
          </View>
        )}

        {battle.opponent_post ? (
          <BattlePostCard
            post={battle.opponent_post}
            isWinner={isResolved && battle.winner_id === battle.opponent_post.user_id}
            isLoser={isResolved && battle.winner_id !== null && battle.winner_id !== battle.opponent_post.user_id}
            isActive={activePostId === battle.opponent_post.id}
            onActivate={() => setActivePostId(battle.opponent_post?.id ?? null)}
            onRated={handleRated}
          />
        ) : (
          <View style={styles.noPostCard}>
            <Text style={styles.noPostText}>Video bekleniyor…</Text>
          </View>
        )}
      </View>
    </View>
  );
}

function hasBattleContent(battle: Battle): boolean {
  return Boolean(battle.challenger_post || battle.opponent_post);
}

// ── Main Screen ────────────────────────────────────────────────────────────


export default function BattlesScreen() {
  const [battles, setBattles] = useState<Battle[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [queueStatus, setQueueStatus] = useState<string>("none");
  const prevQueueStatus = useRef<string>("none");
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Sliding-in animation for match-found banner
  const matchFoundAnim = useRef(new Animated.Value(-80)).current;
  const [showMatchFound, setShowMatchFound] = useState(false);

  const triggerMatchFoundBanner = () => {
    setShowMatchFound(true);
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    Animated.sequence([
      Animated.spring(matchFoundAnim, { toValue: 0, useNativeDriver: true, damping: 12, stiffness: 120 }),
      Animated.delay(3000),
      Animated.timing(matchFoundAnim, { toValue: -80, duration: 400, useNativeDriver: true }),
    ]).start(() => setShowMatchFound(false));
  };

  const loadBattles = useCallback(async (reset = false) => {
    try {
      const p = reset ? 1 : page;
      const { data } = await battlesApi.feed({ page: p, limit: 5 });
      if (reset) {
        setBattles(data.filter(hasBattleContent));
        setPage(2);
      } else {
        setBattles((prev) => [...prev, ...data.filter(hasBattleContent)]);
        setPage(p + 1);
      }
      setHasMore(data.length === 5);

      try {
        const { data: statusData } = await battlesApi.rankedStatus();
        const newStatus = statusData?.status || "none";

        // Detect transition from waiting → matched
        if (prevQueueStatus.current === "waiting" && newStatus === "matched") {
          triggerMatchFoundBanner();
        }
        prevQueueStatus.current = newStatus;
        setQueueStatus(newStatus);
      } catch {
        setQueueStatus("none");
      }
    } catch (e) {
      console.error("Battle feed error", e);
    }
  }, [page]);

  // Auto-poll every 10s while waiting for a match
  useEffect(() => {
    if (queueStatus === "waiting") {
      pollTimer.current = setTimeout(() => {
        loadBattles(true);
      }, 10000);
    } else {
      if (pollTimer.current) {
        clearTimeout(pollTimer.current);
        pollTimer.current = null;
      }
    }
    return () => {
      if (pollTimer.current) clearTimeout(pollTimer.current);
    };
  }, [queueStatus, loadBattles]);

  useFocusEffect(
    useCallback(() => {
      setLoading(true);
      loadBattles(true).finally(() => setLoading(false));
    }, [])
  );

  const handleRefresh = async () => {
    setRefreshing(true);
    await loadBattles(true);
    setRefreshing(false);
  };

  const handleRated = (postId: string, score: number) => {
    setBattles((prev) =>
      prev.map((b) => {
        const update = (p: BattlePost | null): BattlePost | null => {
          if (!p || p.id !== postId) return p;
          const newCount = p.rating_count + 1;
          const newAvg = (p.avg_rating * p.rating_count + score) / newCount;
          return { ...p, avg_rating: newAvg, rating_count: newCount, user_rating: score };
        };
        return {
          ...b,
          challenger_post: update(b.challenger_post),
          opponent_post: update(b.opponent_post),
        };
      })
    );
  };

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator color={COLORS.primary} size="large" />
      </View>
    );
  }

  if (battles.length === 0) {
    return (
      <View style={styles.center}>
        {queueStatus === "waiting" ? (
          <>
            <ActivityIndicator color={COLORS.accent} size="large" style={{ marginBottom: 16 }} />
            <Text style={styles.emptyTitle}>Eşleşme Aranıyor...</Text>
            <Text style={styles.emptyText}>Rankınıza uygun bir rakip bulunduğunda battle başlayacak.</Text>
          </>
        ) : (
          <>
            <Text style={styles.empty}>⚔️</Text>
            <Text style={styles.emptyTitle}>Aktif Battle Yok</Text>
            <Text style={styles.emptyText}>
              Şu an dahil olduğun bir battle yok. Hemen Ranked Battle'a girerek sıraya katıl!
            </Text>
            <TouchableOpacity style={[styles.loadMore, { marginTop: 24, backgroundColor: COLORS.primary }]} onPress={() => router.push('/upload')}>
              <Text style={[styles.loadMoreText, { color: '#fff' }]}>⚡ Ranked Battle'a Katıl</Text>
            </TouchableOpacity>
          </>
        )}
      </View>
    );
  }

  return (
    <View style={{ flex: 1 }}>
      {/* Match-found banner */}
      {showMatchFound && (
        <Animated.View style={[styles.matchFoundBanner, { transform: [{ translateY: matchFoundAnim }] }]}>
          <Text style={styles.matchFoundText}>⚔️ Eşleşme Bulundu! Battle başlıyor...</Text>
        </Animated.View>
      )}

    <ScrollView
      style={styles.container}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor={COLORS.primary} />
      }
      onMomentumScrollEnd={({ nativeEvent }) => {
        const { layoutMeasurement, contentOffset, contentSize } = nativeEvent;
        const isEnd = layoutMeasurement.height + contentOffset.y >= contentSize.height - 20;
        if (isEnd && hasMore) loadBattles();
      }}
    >
      <View style={styles.header}>
        <Text style={styles.headerTitle}>⚔️ Battle Feed</Text>
        {queueStatus === "waiting" ? (
           <Text style={[styles.headerSub, { color: COLORS.accent, fontWeight: 'bold' }]}>⏳ Ranked eşleşme aranıyor...</Text>
        ) : (
           <Text style={styles.headerSub}>İki rakip, bir kazanan. Sen oylarsın!</Text>
        )}
      </View>

      {battles.map((battle) => (
        <BattleCard
          key={battle.matchup_id}
          battle={battle}
          onRated={handleRated}
        />
      ))}

      {hasMore && (
        <TouchableOpacity style={styles.loadMore} onPress={() => loadBattles()}>
          <Text style={styles.loadMoreText}>Daha fazla yükle</Text>
        </TouchableOpacity>
      )}

      <View style={{ height: 40 }} />
    </ScrollView>
    </View>
  );
}


// ── Styles ─────────────────────────────────────────────────────────────────

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: COLORS.bg, padding: 32 },
  header: { padding: 20, paddingTop: 60 },
  headerTitle: { fontSize: 24, fontWeight: "800", color: COLORS.text },
  headerSub: { fontSize: 13, color: COLORS.textMuted, marginTop: 4 },

  // Battle card
  battleCard: {
    backgroundColor: COLORS.surface,
    margin: 12,
    borderRadius: 16,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  battleHeader: {
    flexDirection: "row",
    alignItems: "center",
    padding: 12,
    gap: 8,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  leagueName: { color: COLORS.primary, fontWeight: "700", fontSize: 13, flex: 1 },
  vibeBadge: { flexDirection: "row", alignItems: "center", gap: 4 },
  vibeEmoji: { fontSize: 16 },
  vibePrompt: { color: COLORS.textMuted, fontSize: 12, maxWidth: 100 },
  statusBadge: { backgroundColor: COLORS.card, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8 },
  statusResolved: { backgroundColor: "#16a34a22" },
  statusText: { color: COLORS.text, fontSize: 11, fontWeight: "600" },
  vsDivider: { textAlign: "center", fontSize: 18, color: COLORS.accent, paddingVertical: 8, fontWeight: "800" },
  postsContainer: { gap: 1 },

  // Post card
  postCard: {
    backgroundColor: COLORS.card,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  winnerCard: { borderLeftWidth: 3, borderLeftColor: "#f59e0b" },
  loserCard: { opacity: 0.8 },
  videoWrap: { height: 220, position: "relative" },
  video: { width: "100%", height: "100%" },
  videoPlaceholder: {
    width: "100%",
    height: "100%",
    backgroundColor: "#050505",
    alignItems: "center",
    justifyContent: "center",
  },
  playIcon: { color: "rgba(255,255,255,0.8)", fontSize: 34, marginBottom: 6 },
  playText: { color: COLORS.textMuted, fontSize: 12, fontWeight: "600" },
  winnerBadge: {
    position: "absolute", top: 8, right: 8,
    backgroundColor: "#f59e0b", paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8,
  },
  winnerBadgeText: { color: "#000", fontWeight: "800", fontSize: 12 },
  postInfo: { padding: 12 },
  userRow: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 8 },
  avatar: {
    width: 32, height: 32, borderRadius: 16,
    backgroundColor: COLORS.primary, alignItems: "center", justifyContent: "center",
  },
  avatarText: { color: "#fff", fontWeight: "700", fontSize: 13 },
  username: { color: COLORS.text, fontWeight: "600", fontSize: 13 },
  caption: { color: COLORS.textMuted, fontSize: 12 },
  ratingRow: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 8 },
  avgRating: { color: COLORS.star, fontWeight: "700" },
  ratingCount: { color: COLORS.textMuted, fontSize: 12 },
  vibeScore: { color: COLORS.accent, fontSize: 12, fontWeight: "600" },

  // Stars
  stars: { flexDirection: "row", gap: 4 },
  star: { fontSize: 24, color: COLORS.border },
  starFilled: { color: COLORS.star },

  // No post placeholder
  noPostCard: {
    height: 180,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: COLORS.card,
  },
  noPostText: { color: COLORS.textMuted, fontSize: 14 },

  // Load more
  loadMore: {
    margin: 16,
    padding: 14,
    backgroundColor: COLORS.surface,
    borderRadius: 12,
    alignItems: "center",
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  loadMoreText: { color: COLORS.primary, fontWeight: "600" },

  // Empty state
  empty: { fontSize: 48, marginBottom: 12 },
  emptyTitle: { color: COLORS.text, fontSize: 20, fontWeight: "700", marginBottom: 8 },
  emptyText: { color: COLORS.textMuted, fontSize: 14, textAlign: "center" },

  // Match found banner
  matchFoundBanner: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    zIndex: 100,
    backgroundColor: COLORS.primary,
    paddingVertical: 16,
    paddingHorizontal: 20,
    alignItems: "center",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.3,
    shadowRadius: 8,
    elevation: 10,
  },
  matchFoundText: {
    color: "#fff",
    fontSize: 16,
    fontWeight: "800",
    letterSpacing: 0.5,
  },
});
