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
import { Ionicons } from "@expo/vector-icons";
import { COLORS, normalizeMediaUrl } from "../../src/constants/config";
import { battlesApi, leaderboardApi, ratingsApi } from "../../src/services/api";
import { useLeagueSocket } from "../../src/context/SocketContext";
import { useSettings } from "../../src/context/SettingsContext";
import { useAuth } from "../../src/context/AuthContext";
import { useCelebration } from "../../src/context/CelebrationContext";
import { RankAvatar, rankLabel } from "../../src/components/RankAvatar";
import LottieView from "lottie-react-native";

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

function battleModeLabel(battle: Battle) {
  if (battle.league_id === "RANKED_GLOBAL") return "Global Ranked";
  if (battle.league_id === "CUSTOM_BATTLES") return "Friend Challenge";
  return battle.league_name ?? "Ranked Battle";
}

function AutoVideo({ uri }: { uri: string }) {
  const { colors } = useSettings();
  const styles = getStyles(colors);
  const [muted, setMuted] = useState(true);
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  useEffect(() => {
    player.muted = muted;
  }, [muted, player]);

  return (
    <View style={styles.video}>
      <VideoView player={player} style={styles.video} contentFit="cover" />
      <TouchableOpacity style={styles.soundBtn} onPress={() => setMuted((m) => !m)} hitSlop={8}>
        <Ionicons name={muted ? "volume-mute" : "volume-high"} size={16} color="#fff" />
      </TouchableOpacity>
    </View>
  );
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
  const { colors } = useSettings();
  const { celebrate } = useCelebration();
  const [selected, setSelected] = useState<number | null>(initialRating);
  const [submitting, setSubmitting] = useState(false);

  const handleRate = async (score: number) => {
    if (selected !== null || submitting) return;
    setSelected(score);
    setSubmitting(true);
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    try {
      await ratingsApi.rate(postId, score);
      celebrate({ kind: "stars", count: score });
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
    <View style={{ flexDirection: "row", gap: 6, justifyContent: "center", marginTop: 4 }}>
      {[1, 2, 3, 4, 5].map((s) => {
        const isFilled = selected !== null && s <= selected;
        return (
          <TouchableOpacity
            key={s}
            onPress={() => handleRate(s)}
            disabled={selected !== null || submitting}
            hitSlop={6}
          >
            <Ionicons
              name={isFilled ? "star" : "star-outline"}
              size={24}
              color={isFilled ? colors.star : colors.textMuted}
            />
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

// ── Post Card Component ────────────────────────────────────────────────────

function PostCard({
  post,
  isWinner,
  isLoser,
  onRated,
  ratingDisabledReason,
}: {
  post: BattlePost;
  isWinner: boolean;
  isLoser: boolean;
  onRated: (postId: string, score: number, newAvg: number, count: number) => void;
  ratingDisabledReason?: string | null;
}) {
  const { colors } = useSettings();
  const styles = getStyles(colors);
  const videoUrl = normalizeMediaUrl(post.video_url) ?? post.video_url;

  return (
    <View style={[styles.postCard, isWinner && styles.winnerCard, isLoser && styles.loserCard]}>
      <View style={styles.videoWrap}>
        <AutoVideo uri={videoUrl} />
        {isWinner && (
          <View style={styles.winnerBadge}>
            <Text style={styles.winnerBadgeText}>KAZANDI</Text>
          </View>
        )}
      </View>

      <View style={styles.postInfo}>
        <View style={styles.userRow}>
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{post.username[0]?.toUpperCase()}</Text>
          </View>
          <Text style={styles.username}>@{post.username}</Text>
        </View>

        <View style={styles.ratingRow}>
          <Text style={styles.avgRating}>★ {post.avg_rating.toFixed(1)}</Text>
          {post.vibe_match_score !== null && (
            <Text style={styles.vibeScore}>%{Math.round(post.vibe_match_score)} Vibe</Text>
          )}
        </View>

        {post.caption ? (
          <Text style={styles.caption} numberOfLines={1}>
            {post.caption}
          </Text>
        ) : null}

        <View style={{ marginTop: 8 }}>
          {ratingDisabledReason ? (
            <Text style={{ color: colors.textMuted, fontSize: 11, fontWeight: "700", textAlign: "center" }}>
              {ratingDisabledReason}
            </Text>
          ) : (
            <StarRating postId={post.id} initialRating={post.user_rating} onRated={onRated} />
          )}
        </View>
      </View>
    </View>
  );
}

// ── Battle Card Component ──────────────────────────────────────────────────

function BattleCard({
  battle,
  onRated,
  currentUserId,
}: {
  battle: Battle;
  onRated: (matchupId: string, postId: string, rating: number) => void;
  currentUserId?: string;
}) {
  const { colors } = useSettings();
  const styles = getStyles(colors);
  const cWinner = battle.winner_id === battle.challenger_post?.user_id;
  const oWinner = battle.winner_id === battle.opponent_post?.user_id;
  const isResolved = battle.status === "resolved";
  // Fighters can't rate their own battle — neither their side nor the opponent.
  const isMyBattle =
    !!currentUserId &&
    (battle.challenger_post?.user_id === currentUserId || battle.opponent_post?.user_id === currentUserId);
  const disabledReason = (post: BattlePost | null) =>
    !isMyBattle || !post
      ? null
      : post.user_id === currentUserId
        ? "Senin kombinin"
        : "Kendi karşılaşman — oy veremezsin";

  const handlePostRated = (postId: string, rating: number) => {
    onRated(battle.matchup_id, postId, rating);
  };

  return (
    <View style={styles.battleCard}>
      {/* Header */}
      <View style={styles.battleHeader}>
        <Text style={styles.leagueName} numberOfLines={1}>
          {battleModeLabel(battle)}
        </Text>
        <View style={styles.vibeBadge}>
          <Text style={styles.vibeEmoji}>{battle.vibe_emoji ?? "✨"}</Text>
          <Text style={styles.vibePrompt} numberOfLines={1}>
            {battle.vibe_prompt}
          </Text>
        </View>
        <View style={[styles.statusBadge, isResolved && styles.statusResolved]}>
          <Text style={styles.statusText}>{isResolved ? "Bitti" : "Oylama"}</Text>
        </View>
      </View>

      {/* VS split screen posts container */}
      <View style={styles.postsContainer}>
        {battle.challenger_post ? (
          <PostCard
            post={battle.challenger_post}
            isWinner={isResolved && cWinner}
            isLoser={isResolved && !cWinner}
            onRated={handlePostRated}
            ratingDisabledReason={disabledReason(battle.challenger_post)}
          />
        ) : (
          <View style={styles.noPostCard}>
            <Text style={styles.noPostText}>Video bekleniyor</Text>
          </View>
        )}

        {/* Floating VS Badge overlay */}
        <View style={styles.vsBadgeOverlay}>
          <Text style={styles.vsBadgeText}>VS</Text>
        </View>

        {battle.opponent_post ? (
          <PostCard
            post={battle.opponent_post}
            isWinner={isResolved && oWinner}
            isLoser={isResolved && !oWinner}
            onRated={handlePostRated}
            ratingDisabledReason={disabledReason(battle.opponent_post)}
          />
        ) : (
          <View style={styles.noPostCard}>
            <Text style={styles.noPostText}>Video bekleniyor</Text>
          </View>
        )}
      </View>
    </View>
  );
}

// ── Main Battle Feed Screen ────────────────────────────────────────────────

export default function BattleFeedScreen() {
  const { colors } = useSettings();
  const styles = getStyles(colors);

  const [battles, setBattles] = useState<Battle[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [showMatchFound, setShowMatchFound] = useState(false);
  const [globalRank, setGlobalRank] = useState<number | null>(null);
  // One-time arena entry splash (versus lottie) per app session.
  const [showEntrySplash, setShowEntrySplash] = useState(false);
  const entrySplashShown = useRef(false);
  const entryFade = useRef(new Animated.Value(1)).current;

  useFocusEffect(
    useCallback(() => {
      if (entrySplashShown.current) return;
      entrySplashShown.current = true;
      setShowEntrySplash(true);
      entryFade.setValue(1);
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
      const t = setTimeout(() => {
        Animated.timing(entryFade, { toValue: 0, duration: 420, useNativeDriver: true }).start(() =>
          setShowEntrySplash(false)
        );
      }, 1400);
      return () => clearTimeout(t);
    }, [entryFade])
  );

  // Subscribe to live matchup resolution events
  const { lastEvent } = useLeagueSocket("all");
  const { user } = useAuth();
  const { celebrate } = useCelebration();

  const loadBattles = useCallback(
    async (pageNum = 1, isRefresh = false) => {
      try {
        const limit = 10;
        const { data } = await battlesApi.feed({ page: pageNum, limit });
        const rawItems: Battle[] = Array.isArray(data) ? data : (data.matchups ?? []);
        const items = rawItems.filter((battle) => battle.challenger_post && battle.opponent_post);

        if (isRefresh || pageNum === 1) {
          setBattles(items);
          setPage(1);
          setHasMore(items.length >= limit);
        } else {
          setBattles((prev) => {
            const existing = new Set(prev.map((b) => b.matchup_id));
            const fresh = items.filter((b) => !existing.has(b.matchup_id));
            return [...prev, ...fresh];
          });
          setPage(pageNum);
          setHasMore(items.length >= limit);
        }
      } catch (err) {
        console.warn("Failed to load battles:", err);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    []
  );

  const loadRank = useCallback(async () => {
    try {
      const { data } = await leaderboardApi.top("rank_points", 20);
      setGlobalRank(data.me?.rank ?? null);
    } catch {
      setGlobalRank(null);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      loadBattles(1, true);
      loadRank();
    }, [loadBattles, loadRank])
  );

  // Listen to live ws events (auto-refresh if my resolved battle or matching occurred)
  useEffect(() => {
    if (!lastEvent) return;
    if (lastEvent.type === "matchup_resolved" || lastEvent.type === "match_found") {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      if (lastEvent.type === "match_found") {
        setShowMatchFound(true);
        setTimeout(() => setShowMatchFound(false), 4000);
      }
      // My battle resolved → instant win/defeat moment.
      if (lastEvent.type === "matchup_resolved" && user?.id) {
        const d = lastEvent.data;
        const mine = d.challenger_id === user.id || d.opponent_id === user.id;
        if (mine && d.winner_id) {
          if (d.winner_id === user.id) {
            celebrate({ kind: "win", title: "Düelloyu kazandın! 🏆", subtitle: "RP ve XP hesabına eklendi." });
          } else {
            celebrate({ kind: "defeat", title: "Bu sefer olmadı 😔", subtitle: "Bir sonraki düelloda görüşürüz." });
          }
        }
      }
      loadBattles(1, true);
    }
  }, [lastEvent, loadBattles]);

  const handleRefresh = () => {
    setRefreshing(true);
    loadBattles(1, true);
  };

  const handleRated = (matchupId: string, postId: string, rating: number) => {
    // Optimistic UI update inside feeds
    setBattles((prev) =>
      prev.map((b) => {
        if (b.matchup_id !== matchupId) return b;
        const chall = b.challenger_post;
        const opp = b.opponent_post;
        return {
          ...b,
          challenger_post: chall?.id === postId ? { ...chall, user_rating: rating } : chall,
          opponent_post: opp?.id === postId ? { ...opp, user_rating: rating } : opp,
        };
      })
    );
  };

  if (loading && battles.length === 0) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
      </View>
    );
  }

  return (
    <View style={{ flex: 1 }}>
      {showEntrySplash && (
        <Animated.View pointerEvents="none" style={[styles.entrySplash, { opacity: entryFade }]}>
          <LottieView
            source={require("../../assets/lottie/versus.json")}
            autoPlay
            loop={false}
            style={{ width: 230, height: 230 }}
          />
          <Text style={styles.entrySplashText}>BATTLE ARENA</Text>
        </Animated.View>
      )}
      {showMatchFound && (
        <View style={styles.matchFoundBanner}>
          <Text style={styles.matchFoundText}>⚔️ YENİ DÜELLO EŞLEŞMESİ BULUNDU! ⚔️</Text>
        </View>
      )}

      <ScrollView
        style={styles.container}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor={colors.primary} />
        }
      >
        <View style={styles.header}>
          <Text style={styles.headerTitle}>Battle Arena</Text>
          <Text style={styles.headerSub}>Ranked matchups, custom challenges and live voting</Text>
          {user && (
            <View style={styles.rankPanel}>
              <RankAvatar
                tier={user.rank_tier}
                avatarUrl={user.avatar_url}
                username={user.username}
                size={104}
                animated
              />
              <View style={{ flex: 1 }}>
                <Text style={styles.rankTitle}>{rankLabel(user.rank_tier)}</Text>
                <Text style={styles.rankSub}>{user.rank_points} RP · Global #{globalRank ?? "-"}</Text>
                <Text style={styles.regionSub}>Region: TR/Istanbul · #{globalRank ?? "-"} local preview</Text>
                <View style={styles.rankStats}>
                  <View style={styles.rankStat}>
                    <Text style={styles.rankStatValue}>{user.battle_wins ?? 0}</Text>
                    <Text style={styles.rankStatLabel}>Wins</Text>
                  </View>
                  <View style={styles.rankStat}>
                    <Text style={styles.rankStatValue}>{user.battle_streak ?? 0}</Text>
                    <Text style={styles.rankStatLabel}>Streak</Text>
                  </View>
                  <View style={styles.rankStat}>
                    <Text style={styles.rankStatValue}>{user.weekly_battle_wins ?? 0}</Text>
                    <Text style={styles.rankStatLabel}>Weekly</Text>
                  </View>
                </View>
              </View>
            </View>
          )}
        </View>

        {battles.length === 0 && (
          <View style={[styles.center, { marginTop: 40 }]}>
            <Text style={styles.empty}>⚔️</Text>
            <Text style={styles.emptyTitle}>Henüz düello yok</Text>
            <Text style={styles.emptyText}>
              Followed friends' completed battles will appear here. Use Friends to send a custom challenge.
            </Text>
          </View>
        )}

        {battles.map((battle) => (
          <BattleCard
            key={battle.matchup_id}
            battle={battle}
            onRated={handleRated}
            currentUserId={user?.id}
          />
        ))}

        {hasMore && (
          <TouchableOpacity style={styles.loadMore} onPress={() => loadBattles(page + 1)}>
            <Text style={styles.loadMoreText}>Daha fazla yükle</Text>
          </TouchableOpacity>
        )}

        <View style={{ height: 40 }} />
      </ScrollView>
    </View>
  );
}

// ── Styles ─────────────────────────────────────────────────────────────────

const getStyles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.bg, padding: 32 },
  header: { padding: 20, paddingTop: 60 },
  headerTitle: { fontSize: 24, fontWeight: "800", color: colors.text },
  headerSub: { fontSize: 13, color: colors.textMuted, marginTop: 4 },
  rankPanel: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: colors.surface,
    borderRadius: 16,
    padding: 12,
    marginTop: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  rankTitle: { color: colors.text, fontSize: 20, fontWeight: "900" },
  rankSub: { color: colors.textMuted, fontSize: 13, marginTop: 2, fontWeight: "700" },
  regionSub: { color: colors.primary, fontSize: 12, marginTop: 3, fontWeight: "800" },
  rankStats: { flexDirection: "row", gap: 8, marginTop: 10 },
  rankStat: {
    flex: 1,
    backgroundColor: colors.card,
    borderRadius: 10,
    paddingVertical: 8,
    alignItems: "center",
    borderWidth: 1,
    borderColor: colors.border,
  },
  rankStatValue: { color: colors.text, fontWeight: "900", fontSize: 16 },
  rankStatLabel: { color: colors.textMuted, fontSize: 10, fontWeight: "700", marginTop: 2 },

  // Battle card
  battleCard: {
    backgroundColor: colors.surface,
    margin: 12,
    borderRadius: 16,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: colors.border,
  },
  battleHeader: {
    flexDirection: "row",
    alignItems: "center",
    padding: 12,
    gap: 8,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  leagueName: { color: colors.primary, fontWeight: "700", fontSize: 13, flex: 1 },
  vibeBadge: { flexDirection: "row", alignItems: "center", gap: 4 },
  vibeEmoji: { fontSize: 16 },
  vibePrompt: { color: colors.textMuted, fontSize: 12, maxWidth: 100 },
  statusBadge: { backgroundColor: colors.card, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8 },
  statusResolved: { backgroundColor: "#16a34a22" },
  statusText: { color: colors.text, fontSize: 11, fontWeight: "600" },
  vsDivider: { textAlign: "center", fontSize: 18, color: colors.accent, paddingVertical: 8, fontWeight: "800" },
  postsContainer: { flexDirection: "row", gap: 2, position: "relative" },

  // Post card
  postCard: {
    flex: 1,
    backgroundColor: colors.card,
  },
  winnerCard: { borderWidth: 2, borderColor: "#f59e0b" },
  loserCard: { opacity: 0.6 },
  videoWrap: { height: 240, position: "relative" },
  video: { width: "100%", height: "100%" },
  soundBtn: {
    position: "absolute",
    top: 8,
    left: 8,
    width: 32,
    height: 32,
    borderRadius: 16,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(0,0,0,0.45)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
  },
  videoPlaceholder: {
    width: "100%",
    height: "100%",
    backgroundColor: "#050505",
    alignItems: "center",
    justifyContent: "center",
  },
  playIcon: { color: "rgba(255,255,255,0.8)", fontSize: 34, marginBottom: 6 },
  playText: { color: colors.textMuted, fontSize: 12, fontWeight: "600" },
  winnerBadge: {
    position: "absolute", top: 8, right: 8,
    backgroundColor: "#f59e0b", paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8,
  },
  winnerBadgeText: { color: "#000", fontWeight: "800", fontSize: 12 },
  postInfo: { padding: 12 },
  userRow: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 8 },
  avatar: {
    width: 32, height: 32, borderRadius: 16,
    backgroundColor: colors.primary, alignItems: "center", justifyContent: "center",
  },
  avatarText: { color: "#fff", fontWeight: "700", fontSize: 13 },
  username: { color: colors.text, fontWeight: "600", fontSize: 13 },
  caption: { color: colors.textMuted, fontSize: 12 },
  ratingRow: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 8 },
  avgRating: { color: colors.star, fontWeight: "700" },
  ratingCount: { color: colors.textMuted, fontSize: 12 },
  vibeScore: { color: colors.accent, fontSize: 12, fontWeight: "600" },

  // Stars
  stars: { flexDirection: "row", gap: 4 },
  star: { fontSize: 24, color: colors.border },
  starFilled: { color: colors.star },

  // No post placeholder
  noPostCard: {
    height: 180,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.card,
  },
  noPostText: { color: colors.textMuted, fontSize: 14 },

  // Load more
  loadMore: {
    margin: 16,
    padding: 14,
    backgroundColor: colors.surface,
    borderRadius: 12,
    alignItems: "center",
    borderWidth: 1,
    borderColor: colors.border,
  },
  loadMoreText: { color: colors.primary, fontWeight: "600" },

  // Empty state
  empty: { fontSize: 48, marginBottom: 12 },
  emptyTitle: { color: colors.text, fontSize: 20, fontWeight: "700", marginBottom: 8 },
  emptyText: { color: colors.textMuted, fontSize: 14, textAlign: "center" },

  // Match found banner
  entrySplash: {
    ...StyleSheet.absoluteFillObject,
    zIndex: 90,
    backgroundColor: "rgba(0,0,0,0.88)",
    alignItems: "center",
    justifyContent: "center",
  },
  entrySplashText: {
    color: "#fff",
    fontSize: 22,
    fontWeight: "900",
    letterSpacing: 4,
    marginTop: -16,
  },
  matchFoundBanner: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    zIndex: 100,
    backgroundColor: colors.primary,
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
  vsBadgeOverlay: {
    position: "absolute",
    left: "50%",
    top: "35%",
    marginLeft: -18,
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 10,
    borderWidth: 2,
    borderColor: "#000",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.3,
    shadowRadius: 4,
    elevation: 4,
  },
  vsBadgeText: {
    color: "#fff",
    fontWeight: "900",
    fontSize: 12,
  },
});
