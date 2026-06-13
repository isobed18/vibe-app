import React, { useEffect, useState } from "react";
import { ActivityIndicator, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View, Image } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useVideoPlayer, VideoView } from "expo-video";
import { useIsFocused } from "@react-navigation/native";
import { Ionicons } from "@expo/vector-icons";
import { commentsApi, postsApi } from "../../src/services/api";
import { COLORS, colorWithAlpha, normalizeMediaUrl } from "../../src/constants/config";
import { useSettings } from "../../src/context/SettingsContext";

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
  comment_count?: number;
};

type Comment = {
  id: string;
  username: string;
  avatar_url?: string | null;
  text: string;
  created_at: string;
};

function VideoPlayer({ uri }: { uri: string }) {
  const isFocused = useIsFocused();
  const player = useVideoPlayer(uri, (video) => {
    video.loop = true;
    video.muted = false;
  });

  useEffect(() => {
    if (isFocused) {
      player.play();
    } else {
      player.pause();
    }
  }, [player, isFocused]);

  useEffect(() => {
    player.muted = !isFocused;
  }, [player, isFocused]);

  return <VideoView player={player} style={[s.video, { overflow: "hidden" }]} contentFit="cover" nativeControls />;
}

export default function PostDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors } = useSettings();
  const [post, setPost] = useState<Post | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [commentText, setCommentText] = useState("");
  const [sendingComment, setSendingComment] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadComments = async (postId: string) => {
    try {
      const { data } = await commentsApi.list(postId);
      setComments(data.comments ?? []);
    } catch {
      setComments([]);
    }
  };

  useEffect(() => {
    if (!id) return;
    postsApi.get(id)
      .then(({ data }) => setPost(data))
      .catch((err) => setError(err.response?.data?.detail ?? "Post could not be loaded"))
      .finally(() => setLoading(false));
    loadComments(id);
  }, [id]);

  const addComment = async () => {
    const text = commentText.trim();
    if (!id || !text || sendingComment) return;
    setSendingComment(true);
    try {
      const { data } = await commentsApi.add(id, text);
      setComments((prev) => [...prev, data]);
      setCommentText("");
    } finally {
      setSendingComment(false);
    }
  };

  if (loading) {
    return (
      <View style={[s.center, { backgroundColor: colors.bg }]}>
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }

  if (!post) {
    return (
      <View style={[s.center, { backgroundColor: colors.bg }]}>
        <Text style={[s.error, { color: colors.text }]}>{error || "Post not found"}</Text>
      </View>
    );
  }

  const videoUrl = normalizeMediaUrl(post.video_url) ?? post.video_url;
  const vibeLabel = post.vibe_prompt ? `${post.vibe_emoji ?? "✨"} ${post.vibe_prompt}` : "Freestyle post";

  return (
    <View style={s.container}>
      <VideoPlayer uri={videoUrl} />
      <View style={s.overlay}>
        <View style={s.userRow}>
          <View style={s.avatar}>
            {post.avatar_url ? (
              <Image source={{ uri: normalizeMediaUrl(post.avatar_url) ?? post.avatar_url }} style={{ width: "100%", height: "100%", borderRadius: 21 }} />
            ) : (
              <Text style={s.avatarText}>{post.username[0]?.toUpperCase()}</Text>
            )}
          </View>
          <View style={{ flex: 1 }}>
            <Text style={s.username}>@{post.username}</Text>
            <Text style={s.vibe}>{vibeLabel}</Text>
          </View>
          {post.vibe_match_score !== null && (
            <View style={s.badge}>
              <Text style={s.badgeText}>{Math.round(post.vibe_match_score)}%</Text>
            </View>
          )}
        </View>
        {post.caption ? <Text style={s.caption}>{post.caption}</Text> : null}
        <View style={s.ratingRow}>
          <Ionicons name="star" color={COLORS.star} size={18} />
          <Text style={s.rating}>{post.avg_rating.toFixed(1)} · {post.rating_count} ratings</Text>
        </View>
        <View style={s.commentsPanel}>
          <Text style={s.commentsTitle}>Comments</Text>
          <ScrollView style={s.commentsList} nestedScrollEnabled>
            {comments.length === 0 ? (
              <Text style={s.commentEmpty}>No comments yet.</Text>
            ) : comments.map((comment) => (
              <View key={comment.id} style={s.commentRow}>
                <View style={s.commentAvatar}>
                  {comment.avatar_url ? (
                    <Image source={{ uri: normalizeMediaUrl(comment.avatar_url) ?? comment.avatar_url }} style={{ width: "100%", height: "100%", borderRadius: 12 }} />
                  ) : (
                    <Text style={s.commentAvatarText}>{comment.username[0]?.toUpperCase()}</Text>
                  )}
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={s.commentUser}>@{comment.username}</Text>
                  <Text style={s.commentText}>{comment.text}</Text>
                </View>
              </View>
            ))}
          </ScrollView>
          <View style={s.commentInputRow}>
            <TextInput
              value={commentText}
              onChangeText={setCommentText}
              placeholder="Write a comment"
              placeholderTextColor="rgba(255,255,255,0.55)"
              style={s.commentInput}
              maxLength={500}
            />
            <TouchableOpacity style={[s.sendBtn, (!commentText.trim() || sendingComment) && { opacity: 0.5 }]} onPress={addComment} disabled={!commentText.trim() || sendingComment}>
              <Ionicons name="send" size={16} color="#fff" />
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#000" },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  video: { ...StyleSheet.absoluteFillObject },
  overlay: { position: "absolute", left: 0, right: 0, bottom: 32, padding: 16 },
  userRow: { flexDirection: "row", alignItems: "center", marginBottom: 10 },
  avatar: {
    width: 42,
    height: 42,
    borderRadius: 21,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    marginRight: 10,
  },
  avatarText: { color: "#fff", fontWeight: "800" },
  username: { color: "#fff", fontWeight: "800", fontSize: 16 },
  vibe: { color: COLORS.primary, fontWeight: "700", fontSize: 12 },
  badge: {
    borderWidth: 1,
    borderColor: COLORS.primary,
    borderRadius: 8,
    paddingHorizontal: 8,
    paddingVertical: 4,
    backgroundColor: colorWithAlpha(COLORS.primary, 0.25),
  },
  badgeText: { color: COLORS.primary, fontWeight: "800", fontSize: 12 },
  caption: { color: "#fff", fontSize: 14, marginBottom: 12 },
  ratingRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  rating: { color: "#fff", fontWeight: "700" },
  commentsPanel: {
    marginTop: 14,
    borderRadius: 18,
    backgroundColor: "rgba(0,0,0,0.58)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.14)",
    padding: 12,
    maxHeight: 230,
  },
  commentsTitle: { color: "#fff", fontWeight: "900", marginBottom: 8 },
  commentsList: { maxHeight: 130 },
  commentEmpty: { color: "rgba(255,255,255,0.6)", fontSize: 12 },
  commentRow: { flexDirection: "row", gap: 10, alignItems: "flex-start", marginBottom: 10 },
  commentAvatar: { width: 24, height: 24, borderRadius: 12, backgroundColor: COLORS.primary, alignItems: "center", justifyContent: "center" },
  commentAvatarText: { color: "#fff", fontWeight: "700", fontSize: 10 },
  commentUser: { color: COLORS.primary, fontWeight: "800", fontSize: 12 },
  commentText: { color: "#fff", fontSize: 13, marginTop: 2 },
  commentInputRow: { flexDirection: "row", gap: 8, marginTop: 8, alignItems: "center" },
  commentInput: {
    flex: 1,
    minHeight: 38,
    borderRadius: 14,
    paddingHorizontal: 12,
    color: "#fff",
    backgroundColor: "rgba(255,255,255,0.10)",
  },
  sendBtn: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: COLORS.primary,
  },
  error: { fontSize: 16 },
});
