import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  View, Text, FlatList, StyleSheet, Dimensions,
  ActivityIndicator, TouchableOpacity, RefreshControl,
  TextInput, KeyboardAvoidingView, Platform, Modal, ScrollView,
  Animated, Image,
} from "react-native";
import { useVideoPlayer, VideoView } from "expo-video";
import { postsApi, ratingsApi, vibesApi, likesApi, commentsApi, battlesApi, followsApi } from "../../src/services/api";
import { colorWithAlpha, normalizeMediaUrl } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { useIsFocused } from "@react-navigation/native";
import { useAuth } from "../../src/context/AuthContext";
import { useNotifications } from "../../src/context/NotificationsContext";
import { useSettings } from "../../src/context/SettingsContext";
import LottieView from "lottie-react-native";
import * as Haptics from "expo-haptics";
import { RankAvatar } from "../../src/components/RankAvatar";
import { useCelebration } from "../../src/context/CelebrationContext";

const { height: SCREEN_HEIGHT, width: SCREEN_WIDTH } = Dimensions.get("window");

const makeFeedSeed = () => `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

type Post = {
  id: string;
  username: string;
  avatar_url?: string | null;
  vibe_prompt: string | null;
  vibe_emoji: string | null;
  video_url: string;
  caption: string | null;
  avg_rating: number;
  rating_count: number;
  vibe_match_score: number | null;
  user_rating: number | null;
  user_id: string;
  like_count: number;
  user_liked: boolean;
  comment_count: number;
  is_following?: boolean | null;
};

type Comment = {
  id: string;
  user_id: string;
  username: string;
  avatar_url?: string | null;
  text: string;
  created_at: string;
};

function AutoVideo({ uri, showSoundBtn = true }: { uri: string; showSoundBtn?: boolean }) {
  const { colors } = useSettings();
  const pc = getStylesPc(colors);
  const [muted, setMuted] = useState(true);
  const isFocused = useIsFocused();
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    if (isFocused) {
      player.play();
    } else {
      player.pause();
    }
  }, [player, isFocused]);

  useEffect(() => {
    player.muted = muted || !isFocused;
  }, [muted, player, isFocused]);

  return (
    <View style={{ flex: 1, width: "100%", height: "100%", position: "relative", overflow: "hidden" }}>
      <VideoView
        player={player}
        style={{ width: "100%", height: "100%", overflow: "hidden" }}
        contentFit="cover"
        nativeControls={false}
      />
      {showSoundBtn && (
        <TouchableOpacity style={pc.soundBtn} onPress={() => setMuted((m) => !m)} hitSlop={8}>
          <Ionicons name={(muted || !isFocused) ? "volume-mute" : "volume-high"} size={18} color="#fff" />
        </TouchableOpacity>
      )}
    </View>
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
  const { colors } = useSettings();
  const { celebrate } = useCelebration();
  const [selected, setSelected] = useState(current);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setSelected(current);
  }, [current]);

  const rate = async (score: number) => {
    if (selected !== null || submitting) return;
    try {
      setSubmitting(true);
      await ratingsApi.rate(postId, score);
      setSelected(score);
      celebrate({ kind: "stars", count: score });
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
            size={28}
            color={selected !== null && s <= selected ? colors.star : colors.textMuted}
            style={{ marginHorizontal: 3 }}
          />
        </TouchableOpacity>
      ))}
    </View>
  );
}

// ── Comment Sheet ─────────────────────────────────────────────────────────────
function CommentSheet({
  visible,
  postId,
  currentUserId,
  onClose,
  onCountChange,
}: {
  visible: boolean;
  postId: string;
  currentUserId?: string;
  onClose: () => void;
  onCountChange: (n: number) => void;
}) {
  const { colors } = useSettings();
  const cm = getStylesCm(colors);
  const [comments, setComments] = useState<Comment[]>([]);
  const [loading, setLoading] = useState(false);
  const [text, setText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = async () => {
    if (!postId) return;
    setLoading(true);
    try {
      const { data } = await commentsApi.list(postId);
      setComments(data.comments);
      onCountChange(data.total);
    } catch {}
    finally { setLoading(false); }
  };

  useEffect(() => {
    if (visible) load();
  }, [visible, postId]);

  const submit = async () => {
    const t = text.trim();
    if (!t || submitting) return;
    setSubmitting(true);
    try {
      const { data } = await commentsApi.add(postId, t);
      setComments((prev) => [...prev, data]);
      onCountChange(comments.length + 1);
      setText("");
    } catch {}
    finally { setSubmitting(false); }
  };

  const deleteComment = async (commentId: string) => {
    try {
      await commentsApi.delete(postId, commentId);
      const updated = comments.filter((c) => c.id !== commentId);
      setComments(updated);
      onCountChange(updated.length);
    } catch {}
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <KeyboardAvoidingView
        style={cm.container}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        keyboardVerticalOffset={0}
      >
        {/* Header */}
        <View style={cm.header}>
          <Text style={cm.title}>Comments</Text>
          <TouchableOpacity onPress={onClose}>
            <Ionicons name="close" size={26} color={colors.text} />
          </TouchableOpacity>
        </View>

        {/* Comment list */}
        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ flex: 1 }} />
        ) : (
          <ScrollView style={cm.list} contentContainerStyle={{ paddingBottom: 12 }}>
            {comments.length === 0 && (
              <View style={cm.empty}>
                <Ionicons name="chatbubble-outline" size={40} color={colors.border} />
                <Text style={cm.emptyText}>No comments yet. Be first!</Text>
              </View>
            )}
            {comments.map((c) => (
              <View key={c.id} style={cm.commentRow}>
                <View style={cm.commentAvatar}>
                  {c.avatar_url ? (
                    <Image source={{ uri: normalizeMediaUrl(c.avatar_url) ?? c.avatar_url }} style={{ width: "100%", height: "100%", borderRadius: 15 }} />
                  ) : (
                    <Text style={cm.commentAvatarText}>{c.username[0]?.toUpperCase()}</Text>
                  )}
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={cm.commentUsername}>@{c.username}</Text>
                  <Text style={cm.commentText}>{c.text}</Text>
                </View>
                {c.user_id === currentUserId && (
                  <TouchableOpacity onPress={() => deleteComment(c.id)} style={{ padding: 6 }}>
                    <Ionicons name="trash-outline" size={16} color={colors.danger} />
                  </TouchableOpacity>
                )}
              </View>
            ))}
          </ScrollView>
        )}

        {/* Input */}
        <View style={cm.inputRow}>
          <TextInput
            style={cm.input}
            placeholder="Add a comment…"
            placeholderTextColor={colors.textMuted}
            value={text}
            onChangeText={setText}
            maxLength={500}
            multiline
          />
          <TouchableOpacity
            style={[cm.sendBtn, (!text.trim() || submitting) && { opacity: 0.4 }]}
            onPress={submit}
            disabled={!text.trim() || submitting}
          >
            {submitting ? (
              <ActivityIndicator color="#fff" size="small" />
            ) : (
              <Ionicons name="send" size={18} color="#fff" />
            )}
          </TouchableOpacity>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

// ── Post Card ─────────────────────────────────────────────────────────────────
function PostCard({
  post,
  isVisible,
  currentUserId,
  cardHeight = SCREEN_HEIGHT,
  showFollowButton = false,
  onFollowUser,
}: {
  post: Post;
  isVisible: boolean;
  currentUserId?: string;
  cardHeight?: number;
  showFollowButton?: boolean;
  onFollowUser?: (post: Post) => Promise<void> | void;
}) {
  const { colors } = useSettings();
  const { celebrate } = useCelebration();
  const pc = getStylesPc(colors, cardHeight);
  const [likeBurstKey, setLikeBurstKey] = useState(0);
  const [avgRating, setAvgRating] = useState(post.avg_rating);
  const [ratingCount, setRatingCount] = useState(post.rating_count);
  const [userRating, setUserRating] = useState<number | null>(post.user_rating);
  const [liked, setLiked] = useState(post.user_liked);
  const [likeCount, setLikeCount] = useState(post.like_count);
  const [commentCount, setCommentCount] = useState(post.comment_count);
  const [commentVisible, setCommentVisible] = useState(false);
  const [following, setFollowing] = useState(Boolean(post.is_following));
  const [followLoading, setFollowLoading] = useState(false);
  const [ratingPickerOpen, setRatingPickerOpen] = useState(false);
  const [ratingSubmitting, setRatingSubmitting] = useState(false);
  const [pendingRating, setPendingRating] = useState(0);
  const videoUrl = normalizeMediaUrl(post.video_url) ?? post.video_url;

  useEffect(() => {
    setFollowing(Boolean(post.is_following));
  }, [post.is_following, post.user_id]);

  const handleRated = (score: number) => {
    const n = ratingCount + 1;
    setAvgRating((avgRating * ratingCount + score) / n);
    setRatingCount(n);
    setUserRating(score); // mark as rated locally so it persists across focus events
  };

  const toggleLike = async () => {
    const wasLiked = liked;
    try {
      const { data } = await likesApi.toggle(post.id);
      setLiked(data.liked);
      setLikeCount(data.like_count);
      if (data.liked && !wasLiked) {
        Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
        setLikeBurstKey((k) => k + 1);
      }
    } catch {}
  };

  const canRate = post.user_id !== currentUserId && userRating === null;

  const toggleRatingPicker = () => {
    if (!canRate || ratingSubmitting) return;
    setPendingRating(0);
    setRatingPickerOpen((open) => !open);
  };

  const submitRating = async (score: number) => {
    if (!canRate || ratingSubmitting) return;
    setPendingRating(score);
    setRatingSubmitting(true);
    try {
      await ratingsApi.rate(post.id, score);
      handleRated(score);
      setRatingPickerOpen(false);
      celebrate({ kind: "stars", count: score });
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    } catch {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
    } finally {
      setRatingSubmitting(false);
    }
  };

  const handleFollow = async () => {
    if (followLoading) return;
    setFollowLoading(true);
    try {
      if (following) {
        await followsApi.unfollow(post.user_id);
        setFollowing(false);
        Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
      } else if (onFollowUser) {
        await onFollowUser(post);
        setFollowing(true);
      } else {
        await followsApi.follow(post.user_id);
        setFollowing(true);
      }
    } catch {
    } finally {
      setFollowLoading(false);
    }
  };

  const canFollow = showFollowButton && post.user_id !== currentUserId;

  return (
    <View style={pc.container}>
      {isVisible ? (
        <AutoVideo uri={videoUrl} />
      ) : (
        <View style={pc.videoPlaceholder}>
          <Ionicons name="play-circle-outline" size={56} color="rgba(255,255,255,0.72)" />
        </View>
      )}

      {/* Right-side action buttons */}
      <View style={pc.sideActions}>
        {/* Like */}
        <TouchableOpacity style={pc.actionBtn} onPress={toggleLike}>
          {likeBurstKey > 0 && (
            <View pointerEvents="none" style={pc.likeBurst}>
              <LottieView
                key={likeBurstKey}
                source={require("../../assets/lottie/heartlike_burst.json")}
                autoPlay
                loop={false}
                style={{ width: 90, height: 90 }}
              />
            </View>
          )}
          <Ionicons
            name={liked ? "heart" : "heart-outline"}
            size={28}
            color={liked ? "#ff4466" : "#fff"}
          />
          <Text style={pc.actionCount}>{likeCount}</Text>
        </TouchableOpacity>

        {/* Rating */}
        <TouchableOpacity
          style={[pc.actionBtn, ratingPickerOpen && pc.actionBtnActive]}
          onPress={toggleRatingPicker}
          disabled={!canRate || ratingSubmitting}
          activeOpacity={0.85}
        >
          <Ionicons
            name={userRating !== null ? "star" : "star-outline"}
            size={28}
            color={userRating !== null ? colors.star : "#fff"}
          />
          <Text style={pc.actionCount}>
            {userRating !== null ? userRating : avgRating > 0 ? avgRating.toFixed(1) : "0"}
          </Text>
        </TouchableOpacity>

        {/* Comment */}
        <TouchableOpacity style={pc.actionBtn} onPress={() => setCommentVisible(true)}>
          <Ionicons name="chatbubble-outline" size={26} color="#fff" />
          <Text style={pc.actionCount}>{commentCount}</Text>
        </TouchableOpacity>
      </View>

      {ratingPickerOpen && (
        <View style={pc.ratingPicker}>
          {[1, 2, 3, 4, 5].map((score) => (
            <TouchableOpacity
              key={score}
              onPress={() => submitRating(score)}
              onPressIn={() => setPendingRating(score)}
              disabled={ratingSubmitting}
              style={pc.ratingPickerStar}
              activeOpacity={0.8}
            >
              <Ionicons
                name={score <= pendingRating ? "star" : "star-outline"}
                size={28}
                color={score <= pendingRating ? colors.star : "#fff"}
              />
            </TouchableOpacity>
          ))}
        </View>
      )}

      <View style={pc.overlay}>
        <View style={pc.userRow}>
          <View style={pc.avatar}>
            {post.avatar_url ? (
              <Image source={{ uri: normalizeMediaUrl(post.avatar_url) ?? post.avatar_url }} style={{ width: "100%", height: "100%", borderRadius: 18 }} />
            ) : (
              <Text style={pc.avatarText}>{post.username[0].toUpperCase()}</Text>
            )}
          </View>
          <View style={{ flex: 1 }}>
            <Text style={pc.username}>@{post.username}</Text>
            <Text style={pc.vibeTag}>{post.vibe_prompt ? `${post.vibe_emoji ?? "🎨"} ${post.vibe_prompt}` : "Freestyle post"}</Text>
          </View>
          {canFollow && (
            <TouchableOpacity
              style={[pc.followBtn, following && pc.followBtnDone]}
              onPress={handleFollow}
              disabled={followLoading}
              activeOpacity={0.85}
            >
              {followLoading ? (
                <ActivityIndicator color="#fff" size="small" />
              ) : (
                <>
                  <Ionicons
                    name={following ? "checkmark" : "person-add-outline"}
                    size={15}
                    color="#fff"
                  />
                  <Text style={pc.followText}>{following ? "Takipte" : "Takip Et"}</Text>
                </>
              )}
            </TouchableOpacity>
          )}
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
            <Text style={{ color: colors.textMuted, fontSize: 12 }}>
              Your post is visible in the feed.
            </Text>
          ) : userRating === null ? (
            <>
              <Text style={{ color: colors.textMuted, fontSize: 12 }}>Rate this fit</Text>
              <StarRating postId={post.id} current={null} onRated={handleRated} />
            </>
          ) : (
            <>
              <StarRating postId={post.id} current={Math.round(avgRating)} onRated={() => {}} />
              <Text style={{ color: colors.textMuted, fontSize: 12, marginTop: 4, textAlign: 'center' }}>
                Senin puanın: {userRating} ★
              </Text>
            </>
          )}
        </View>
      </View>

      <CommentSheet
        visible={commentVisible}
        postId={post.id}
        currentUserId={currentUserId}
        onClose={() => setCommentVisible(false)}
        onCountChange={setCommentCount}
      />
    </View>
  );
}

// ── Split Battle Card components ──────────────────────────────────────────────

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
  challenger_rank?: string | null;
  opponent_rank?: string | null;
  challenger_avatar?: string | null;
  opponent_avatar?: string | null;
  winner_id: string | null;
  resolved_at: string | null;
};

function SplitStarRating({
  postId,
  current,
  onRated,
}: {
  postId: string;
  current: number | null;
  onRated: (s: number) => void;
}) {
  const { colors } = useSettings();
  const { celebrate } = useCelebration();
  const [selected, setSelected] = useState(current);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setSelected(current);
  }, [current]);

  const rate = async (score: number) => {
    if (selected !== null || submitting) return;
    try {
      setSubmitting(true);
      await ratingsApi.rate(postId, score);
      setSelected(score);
      celebrate({ kind: "stars", count: score });
      onRated(score);
    } catch {}
    finally { setSubmitting(false); }
  };

  return (
    <View style={{ flexDirection: "row", justifyContent: "center", marginTop: 4 }}>
      {[1, 2, 3, 4, 5].map((s) => (
        <TouchableOpacity
          key={s}
          onPress={() => rate(s)}
          disabled={selected !== null || submitting}
        >
          <Ionicons
            name={selected !== null && s <= selected ? "star" : "star-outline"}
            size={18}
            color={selected !== null && s <= selected ? colors.star : colors.textMuted}
            style={{ marginHorizontal: 1 }}
          />
        </TouchableOpacity>
      ))}
    </View>
  );
}

function SplitWinnerBadge() {
  const { colors } = useSettings();
  const fbc = getStylesFbc(colors);
  return (
    <View style={fbc.winnerBadge}>
      <Text style={fbc.winnerBadgeText}>👑 KAZANAN</Text>
    </View>
  );
}

function FeedBattleCard({
  battle,
  isVisible,
  currentUserId,
  cardHeight = SCREEN_HEIGHT,
}: {
  battle: Battle;
  isVisible: boolean;
  currentUserId?: string;
  cardHeight?: number;
}) {
  const { colors } = useSettings();
  const fbc = getStylesFbc(colors, cardHeight);
  const isResolved = battle.status === "resolved";

  const [challenger, setChallenger] = useState(battle.challenger_post);
  const [opponent, setOpponent] = useState(battle.opponent_post);
  const [introDone, setIntroDone] = useState(false);
  const [fullscreenUri, setFullscreenUri] = useState<string | null>(null);
  const intro = useRef(new Animated.Value(0)).current;

  // The viewer can never rate a battle they are fighting in (either side).
  const isMyBattle =
    !!currentUserId &&
    (challenger?.user_id === currentUserId || opponent?.user_id === currentUserId);

  useEffect(() => {
    if (!isVisible || introDone || !challenger || !opponent) return;
    intro.setValue(0);
    Animated.sequence([
      Animated.timing(intro, { toValue: 1, duration: 700, useNativeDriver: true }),
      Animated.delay(1100),
      Animated.timing(intro, { toValue: 2, duration: 520, useNativeDriver: true }),
    ]).start(() => setIntroDone(true));
  }, [isVisible, introDone, challenger, opponent, intro]);

  const handleRate = (postId: string, score: number) => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    const update = (p: BattlePost | null): BattlePost | null => {
      if (!p || p.id !== postId) return p;
      const newCount = p.rating_count + 1;
      const newAvg = (p.avg_rating * p.rating_count + score) / newCount;
      return { ...p, avg_rating: newAvg, rating_count: newCount, user_rating: score };
    };
    setChallenger((c) => update(c));
    setOpponent((o) => update(o));
  };

  const renderSide = (post: BattlePost | null, rankTier?: string | null) => {
    if (!post) {
      return (
        <View style={fbc.noPost}>
          <Text style={fbc.noPostText}>Bekleniyor...</Text>
        </View>
      );
    }
    const uri = normalizeMediaUrl(post.video_url) ?? post.video_url;
    return (
      <View style={{ flex: 1 }}>
        <View style={fbc.videoWrap}>
          {/* Both sides play simultaneously while the card is on screen. */}
          {isVisible ? (
            <AutoVideo uri={uri} showSoundBtn={false} />
          ) : (
            <View style={fbc.videoPlaceholder}>
              <Ionicons name="play-circle-outline" size={40} color="rgba(255,255,255,0.7)" />
            </View>
          )}
          <TouchableOpacity style={fbc.fullscreenBtn} onPress={() => setFullscreenUri(uri)} hitSlop={8}>
            <Ionicons name="expand-outline" size={16} color="#fff" />
          </TouchableOpacity>
          {isResolved && battle.winner_id === post.user_id && <SplitWinnerBadge />}
        </View>

        <View style={fbc.infoOverlay}>
          <View style={fbc.userRow}>
            {/* Static (last-frame) rank badge after the intro animation. */}
            {introDone && (
              <RankAvatar
                tier={rankTier}
                avatarUrl={post.avatar_url ? normalizeMediaUrl(post.avatar_url) ?? post.avatar_url : null}
                username={post.username}
                size={44}
                animated={false}
              />
            )}
            <Text style={fbc.username}>@{post.username}</Text>
          </View>
          <Text style={fbc.ratingText}>
            ★ {post.avg_rating > 0 ? post.avg_rating.toFixed(1) : "—"} · {post.rating_count} oy
          </Text>

          {isMyBattle ? (
            <Text style={fbc.myPostText}>
              {post.user_id === currentUserId ? "Senin Kombinin" : "Kendi karşılaşman — oy veremezsin"}
            </Text>
          ) : post.user_rating === null ? (
            <SplitStarRating postId={post.id} current={null} onRated={(score) => handleRate(post.id, score)} />
          ) : (
            <>
              <SplitStarRating postId={post.id} current={Math.round(post.avg_rating)} onRated={() => {}} />
              <Text style={fbc.ratedText}>Puanın: {post.user_rating} ★</Text>
            </>
          )}
        </View>
      </View>
    );
  };

  return (
    <View style={fbc.container}>
      {/* Top vibe details overlay */}
      <View style={fbc.topOverlay}>
        <Text style={fbc.leagueName}>{battle.league_name ?? "⚔️ Ranked Düello"}</Text>
        <View style={fbc.vibeBadge}>
          <Text style={fbc.vibeEmoji}>{battle.vibe_emoji ?? "🎨"}</Text>
          <Text style={fbc.vibePrompt}>{battle.vibe_prompt ?? "Vibe"}</Text>
        </View>
      </View>

      {/* Main split screen layout */}
      <View style={fbc.splitLayout}>
        <View style={fbc.side}>{renderSide(challenger, battle.challenger_rank)}</View>
        <View style={fbc.side}>{renderSide(opponent, battle.opponent_rank)}</View>

        {/* VS Floating Badge */}
        <View style={fbc.vsOverlay}>
          <Text style={fbc.vsText}>VS</Text>
        </View>
      </View>

      {/* Fullscreen viewer */}
      <Modal visible={!!fullscreenUri} animationType="fade" onRequestClose={() => setFullscreenUri(null)}>
        <View style={fbc.fullscreenWrap}>
          {fullscreenUri && <AutoVideo uri={fullscreenUri} />}
          <TouchableOpacity style={fbc.fullscreenClose} onPress={() => setFullscreenUri(null)} hitSlop={10}>
            <Ionicons name="close" size={28} color="#fff" />
          </TouchableOpacity>
        </View>
      </Modal>

      {/* First-view intro: animated rank rings (profile photo inside) + VS
          lottie appear BIG in the center, then shrink toward each side's
          avatar position. After it finishes, ranks render as still frames. */}
      {!introDone && isVisible && challenger && opponent && (
        <Animated.View
          pointerEvents="none"
          style={[
            fbc.introOverlay,
            {
              opacity: intro.interpolate({ inputRange: [0, 0.18, 1, 1.85, 2], outputRange: [0, 1, 1, 1, 0] }),
            },
          ]}
        >
          <Animated.View
            style={{
              position: "absolute",
              transform: [
                { translateX: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [-120, -120, -SCREEN_WIDTH * 0.25] }) },
                { translateY: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [0, 0, cardHeight * 0.32] }) },
                { scale: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [1.45, 1.2, 0.3] }) },
              ],
            }}
          >
            <RankAvatar
              tier={battle.challenger_rank}
              avatarUrl={challenger.avatar_url ? normalizeMediaUrl(challenger.avatar_url) ?? challenger.avatar_url : null}
              username={challenger.username}
              size={150}
              animated
            />
          </Animated.View>
          <Animated.View
            style={[
              fbc.introVs,
              {
                position: "absolute",
                transform: [{ scale: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [0.3, 1.15, 0.4] }) }],
              },
            ]}
          >
            <LottieView
              source={require("../../assets/lottie/versus.json")}
              autoPlay
              loop
              style={{ width: 150, height: 150 }}
            />
          </Animated.View>
          <Animated.View
            style={{
              position: "absolute",
              transform: [
                { translateX: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [120, 120, SCREEN_WIDTH * 0.25] }) },
                { translateY: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [0, 0, cardHeight * 0.32] }) },
                { scale: intro.interpolate({ inputRange: [0, 1, 2], outputRange: [1.45, 1.2, 0.3] }) },
              ],
            }}
          >
            <RankAvatar
              tier={battle.opponent_rank}
              avatarUrl={opponent.avatar_url ? normalizeMediaUrl(opponent.avatar_url) ?? opponent.avatar_url : null}
              username={opponent.username}
              size={150}
              animated
            />
          </Animated.View>
        </Animated.View>
      )}
    </View>
  );
}

const getStylesFbc = (colors: any, cardHeight = SCREEN_HEIGHT) => StyleSheet.create({
  container: {
    height: cardHeight,
    backgroundColor: "#000",
    position: "relative",
  },
  topOverlay: {
    position: "absolute",
    top: 110,
    left: 16,
    right: 16,
    zIndex: 20,
    backgroundColor: "rgba(0,0,0,0.6)",
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.15)",
    alignItems: "center",
  },
  leagueName: {
    color: colors.primary,
    fontWeight: "800",
    fontSize: 12,
    textTransform: "uppercase",
    letterSpacing: 1,
  },
  vibeBadge: {
    flexDirection: "row",
    alignItems: "center",
    marginTop: 4,
    gap: 6,
  },
  vibeEmoji: {
    fontSize: 16,
  },
  vibePrompt: {
    color: "#fff",
    fontWeight: "700",
    fontSize: 14,
  },
  splitLayout: {
    flex: 1,
    flexDirection: "row",
  },
  side: {
    flex: 1,
    borderWidth: 0.5,
    borderColor: "rgba(255,255,255,0.05)",
    overflow: "hidden",
  },
  videoWrap: {
    flex: 1,
    backgroundColor: "#050505",
    overflow: "hidden",
  },
  videoPlaceholder: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "#080808",
    alignItems: "center",
    justifyContent: "center",
  },
  infoOverlay: {
    position: "absolute",
    bottom: 90,
    left: 8,
    right: 8,
    backgroundColor: "rgba(0,0,0,0.75)",
    borderRadius: 12,
    padding: 10,
    alignItems: "center",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.1)",
  },
  username: {
    color: "#fff",
    fontWeight: "700",
    fontSize: 12,
  },
  ratingText: {
    color: colors.textMuted,
    fontSize: 11,
    marginTop: 2,
  },
  myPostText: {
    color: colors.primary,
    fontSize: 11,
    fontWeight: "600",
    marginTop: 6,
  },
  ratedText: {
    color: colors.star,
    fontSize: 12,
    fontWeight: "600",
    marginTop: 6,
  },
  vsOverlay: {
    position: "absolute",
    left: "50%",
    top: "45%",
    marginLeft: -22,
    marginTop: -22,
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 10,
    borderWidth: 3,
    borderColor: "#000",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.5,
    shadowRadius: 5,
    elevation: 8,
  },
  vsText: {
    color: "#fff",
    fontWeight: "900",
    fontSize: 14,
  },
  winnerBadge: {
    position: "absolute",
    top: 170,
    alignSelf: "center",
    backgroundColor: "#f59e0b",
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 8,
    zIndex: 5,
  },
  winnerBadgeText: {
    color: "#000",
    fontWeight: "800",
    fontSize: 9,
  },
  noPost: {
    flex: 1,
    backgroundColor: "#111",
    alignItems: "center",
    justifyContent: "center",
  },
  noPostText: {
    color: colors.textMuted,
    fontSize: 13,
  },
  introOverlay: {
    ...StyleSheet.absoluteFillObject,
    zIndex: 40,
    backgroundColor: "rgba(0,0,0,0.68)",
    alignItems: "center",
    justifyContent: "center",
  },
  introAvatar: {
    width: 72,
    height: 72,
    borderRadius: 36,
    backgroundColor: colors.primary,
    borderWidth: 3,
    borderColor: "#fff",
    alignItems: "center",
    justifyContent: "center",
  },
  introAvatarText: { color: "#fff", fontSize: 26, fontWeight: "900" },
  introVs: {
    width: 150,
    height: 150,
    alignItems: "center",
    justifyContent: "center",
  },
  introVsText: { color: "#050505", fontSize: 18, fontWeight: "900" },
  userRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  fullscreenBtn: {
    position: "absolute",
    top: 175,
    right: 8,
    width: 30,
    height: 30,
    borderRadius: 15,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(0,0,0,0.5)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.25)",
    zIndex: 6,
  },
  fullscreenWrap: { flex: 1, backgroundColor: "#000" },
  fullscreenClose: {
    position: "absolute",
    top: 54,
    right: 18,
    width: 40,
    height: 40,
    borderRadius: 20,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(0,0,0,0.55)",
  },
});

const getStylesPc = (colors: any, cardHeight = SCREEN_HEIGHT) => StyleSheet.create({
  container: { height: cardHeight, backgroundColor: "#000" },
  video: { ...StyleSheet.absoluteFillObject },
  soundBtn: {
    position: "absolute",
    top: 72,
    right: 16,
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "rgba(0,0,0,0.45)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
  },
  videoPlaceholder: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: "#050505",
    alignItems: "center",
    justifyContent: "center",
  },
  sideActions: {
    position: "absolute",
    right: 14,
    bottom: 112,
    alignItems: "center",
    gap: 18,
    zIndex: 20,
  },
  actionBtn: { alignItems: "center", gap: 4 },
  likeBurst: {
    position: "absolute",
    top: -31,
    left: -31,
    width: 90,
    height: 90,
    zIndex: 5,
  },
  actionBtnActive: {
    transform: [{ scale: 1.08 }],
  },
  actionCount: { color: "#fff", fontSize: 12, fontWeight: "700", textShadowColor: "rgba(0,0,0,0.7)", textShadowOffset: { width: 0, height: 1 }, textShadowRadius: 3 },
  overlay: { position: "absolute", bottom: 24, left: 0, right: 70, paddingHorizontal: 16 },
  userRow: { flexDirection: "row", alignItems: "center", marginBottom: 8 },
  avatar: {
    width: 40, height: 40, borderRadius: 20, backgroundColor: colors.primary,
    justifyContent: "center", alignItems: "center", marginRight: 10,
  },
  avatarText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  username: { color: "#fff", fontWeight: "700", fontSize: 15 },
  vibeTag: { color: colors.primary, fontSize: 12, fontWeight: "600" },
  followBtn: {
    minWidth: 88,
    height: 34,
    borderRadius: 17,
    backgroundColor: colors.primary,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
    marginLeft: 8,
    paddingHorizontal: 10,
  },
  followBtnDone: {
    backgroundColor: "rgba(255,255,255,0.18)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.28)",
  },
  followText: { color: "#fff", fontSize: 12, fontWeight: "800" },
  matchBadge: {
    backgroundColor: colorWithAlpha(colors.primary, 0.3), borderRadius: 20,
    paddingHorizontal: 10, paddingVertical: 4, borderWidth: 1, borderColor: colors.primary,
  },
  matchText: { color: colors.primary, fontSize: 11, fontWeight: "700" },
  caption: { color: "#fff", fontSize: 14, marginBottom: 8 },
  ratingPicker: {
    position: "absolute",
    right: 64,
    bottom: 168,
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: "rgba(0,0,0,0.78)",
    borderRadius: 24,
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.18)",
    paddingHorizontal: 8,
    paddingVertical: 7,
    gap: 3,
    zIndex: 30,
  },
  ratingPickerStar: {
    width: 32,
    height: 32,
    alignItems: "center",
    justifyContent: "center",
  },
  ratingBox: {
    display: "none",
  },
  ratingInfo: { color: colors.text, fontSize: 13, marginBottom: 6 },
});

const getStylesCm = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingTop: 16, paddingHorizontal: 20, paddingBottom: 12,
    borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "800", fontSize: 18 },
  list: { flex: 1, paddingHorizontal: 16, paddingTop: 8 },
  empty: { alignItems: "center", justifyContent: "center", paddingTop: 60, gap: 12 },
  emptyText: { color: colors.textMuted, fontSize: 14 },
  commentRow: {
    flexDirection: "row", alignItems: "flex-start", gap: 10,
    paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: colors.border,
  },
  commentAvatar: {
    width: 34, height: 34, borderRadius: 17, backgroundColor: colors.primary,
    alignItems: "center", justifyContent: "center",
  },
  commentAvatarText: { color: "#fff", fontWeight: "700", fontSize: 13 },
  commentUsername: { color: colors.primary, fontWeight: "700", fontSize: 12 },
  commentText: { color: colors.text, fontSize: 14, marginTop: 2, lineHeight: 18 },
  inputRow: {
    flexDirection: "row", alignItems: "flex-end", gap: 10,
    paddingHorizontal: 16, paddingVertical: 12,
    borderTopWidth: 1, borderTopColor: colors.border,
    backgroundColor: colors.surface,
  },
  input: {
    flex: 1, backgroundColor: colors.card, borderRadius: 20,
    paddingHorizontal: 14, paddingVertical: 10,
    color: colors.text, fontSize: 14, maxHeight: 100,
    borderWidth: 1, borderColor: colors.border,
  },
  sendBtn: {
    width: 42, height: 42, borderRadius: 21,
    backgroundColor: colors.primary, alignItems: "center", justifyContent: "center",
  },
});

export default function FeedScreen() {
  const { user } = useAuth();
  const { colors } = useSettings();
  const s = getStylesS(colors);
  const router = useRouter();
  const { unreadCount, refresh: refreshUnread } = useNotifications();
  const [feedTab, setFeedTab] = useState<"discover" | "following">("discover");

  type FeedItem =
    | { type: "post"; data: Post }
    | { type: "battle"; data: Battle };

  const [posts, setPosts] = useState<FeedItem[]>([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [vibe, setVibe] = useState<{
    prompt_text: string; emoji: string | null; hours_remaining: number | null;
  } | null>(null);
  const [visibleIndex, setVisibleIndex] = useState(0);
  const [listHeight, setListHeight] = useState(SCREEN_HEIGHT);
  const feedSeedRef = useRef(makeFeedSeed());

  const fetchVibe = async () => {
    try { const { data } = await vibesApi.current(); setVibe(data); } catch {}
  };

  const fetchPosts = async (p = 1, reset = false, tab = feedTab) => {
    if (loading) return;
    setLoading(true);
    try {
      const postsRes = await postsApi.feed({
        page: p,
        limit: 10,
        following: tab === "following",
        include_own: false,
        shuffle_seed: tab === "discover" ? feedSeedRef.current : undefined,
      });
      
      const newPosts = postsRes.data.posts || [];
      let mixedItems: FeedItem[] = newPosts.map((post: any) => ({ type: "post" as const, data: post }));
      
      if (tab === "discover" && p === 1 && newPosts.length > 0) {
        try {
          const battlesRes = await battlesApi.feed({ page: 1, limit: 3 });
          const activeBattles = (battlesRes.data || []).filter(
            (battle: Battle) => battle.challenger_post && battle.opponent_post
          );
          
          let battleIndex = 0;
          const temp: FeedItem[] = [];
          for (let i = 0; i < mixedItems.length; i++) {
            temp.push(mixedItems[i]);
            if ((i + 1) % 3 === 0 && battleIndex < activeBattles.length) {
              temp.push({ type: "battle" as const, data: activeBattles[battleIndex] });
              battleIndex++;
            }
          }
          while (battleIndex < activeBattles.length) {
            temp.push({ type: "battle" as const, data: activeBattles[battleIndex] });
            battleIndex++;
          }
          mixedItems = temp;
        } catch (e) {
          console.error("Failed to load battles for feed", e);
        }
      }
      
      setPosts((prev) => reset ? mixedItems : [...prev, ...mixedItems]);
      setHasMore(postsRes.data.has_more);
      setPage(p);
    } catch {}
    setLoading(false);
  };

  const refresh = async () => {
    setRefreshing(true);
    feedSeedRef.current = makeFeedSeed();
    setVisibleIndex(0);
    await fetchVibe();
    await fetchPosts(1, true, feedTab);
    setRefreshing(false);
  };

  useFocusEffect(useCallback(() => {
    fetchVibe();
    fetchPosts(1, true, feedTab);
    refreshUnread();
  }, [feedTab]));

  const switchTab = (tab: "discover" | "following") => {
    if (tab === feedTab) return;
    setFeedTab(tab);
    setPosts([]);
    setPage(1);
    setHasMore(true);
    setVisibleIndex(0);
    feedSeedRef.current = makeFeedSeed();
  };

  const onViewableItemsChanged = useRef(({ viewableItems }: any) => {
    if (viewableItems.length > 0) setVisibleIndex(viewableItems[0].index);
  });

  const followPostAuthor = async (post: Post) => {
    let followed = false;
    try {
      await followsApi.follow(post.user_id);
      followed = true;
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    } catch (error: any) {
      if (error?.response?.status === 409) {
        followed = true;
      } else {
        Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
        throw error;
      }
    } finally {
      if (followed) {
        setPosts((prev) => prev.map((item) => {
          if (item.type !== "post" || item.data.user_id !== post.user_id) return item;
          return { ...item, data: { ...item.data, is_following: true } };
        }));
      }
    }
  };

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
        <TouchableOpacity
          style={s.notificationTab}
          onPress={() => router.push("/notifications")}
          hitSlop={10}
        >
          <Ionicons name="notifications-outline" size={22} color={colors.text} />
          {unreadCount > 0 && (
            <View style={s.bellBadge}>
              <Text style={s.bellBadgeText}>{unreadCount > 99 ? "99+" : unreadCount}</Text>
            </View>
          )}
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
        <View
          style={s.feedViewport}
          onLayout={(event) => {
            const nextHeight = Math.round(event.nativeEvent.layout.height);
            if (nextHeight > 0 && nextHeight !== listHeight) {
              setListHeight(nextHeight);
            }
          }}
        >
          <FlatList
            data={posts}
            keyExtractor={(item) => item.type === "battle" ? `battle-${item.data.matchup_id}` : `post-${item.data.id}`}
            renderItem={({ item, index }) => (
              item.type === "battle" ? (
                <FeedBattleCard
                  battle={item.data}
                  isVisible={index === visibleIndex}
                  currentUserId={user?.id}
                  cardHeight={listHeight}
                />
              ) : (
                <PostCard
                  post={item.data}
                  isVisible={index === visibleIndex}
                  currentUserId={user?.id}
                  cardHeight={listHeight}
                  showFollowButton={feedTab === "discover"}
                  onFollowUser={followPostAuthor}
                />
              )
            )}
            pagingEnabled
            snapToInterval={listHeight}
            snapToAlignment="start"
            decelerationRate="fast"
            disableIntervalMomentum
            getItemLayout={(_, index) => ({
              length: listHeight,
              offset: listHeight * index,
              index,
            })}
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
              ? <ActivityIndicator color={colors.primary} style={{ padding: 20 }} />
              : null}
            refreshControl={
              <RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.primary} />
            }
          />
        </View>
      )}
    </View>
  );
}

const getStylesS = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  feedViewport: { flex: 1, backgroundColor: "#000" },
  notificationTab: {
    width: 52,
    paddingVertical: 12,
    alignItems: "center",
    justifyContent: "center",
    borderLeftWidth: 1,
    borderLeftColor: colors.border,
  },
  bellBadge: {
    position: "absolute", top: 2, right: 2, minWidth: 18, height: 18,
    borderRadius: 9, backgroundColor: "#ef4444", paddingHorizontal: 4,
    justifyContent: "center", alignItems: "center",
    borderWidth: 1.5, borderColor: "#000",
  },
  bellBadgeText: { color: "#fff", fontSize: 10, fontWeight: "800" },
  tabBar: {
    flexDirection: "row",
    paddingTop: 52,
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  tab: {
    flex: 1, paddingVertical: 12, alignItems: "center",
  },
  tabActive: {
    borderBottomWidth: 2,
    borderBottomColor: colors.primary,
  },
  tabText: { color: colors.textMuted, fontWeight: "600", fontSize: 14 },
  tabTextActive: { color: colors.primary },
  vibeBanner: {
    backgroundColor: colorWithAlpha(colors.primary, 0.15), borderBottomWidth: 1,
    borderBottomColor: colors.primary, padding: 10, alignItems: "center",
  },
  vibeText: { color: colors.text, fontSize: 13 },
  vibePrompt: { color: colors.primary, fontWeight: "700" },
  vibeTime: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  empty: { flex: 1, justifyContent: "center", alignItems: "center", padding: 32 },
  emptyTitle: { color: colors.text, fontSize: 18, fontWeight: "700", textAlign: "center" },
  emptySub: { color: colors.textMuted, fontSize: 14, marginTop: 6, textAlign: "center" },
});
