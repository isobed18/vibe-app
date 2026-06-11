import React, { useEffect, useState } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useVideoPlayer, VideoView } from "expo-video";
import { Ionicons } from "@expo/vector-icons";
import { postsApi } from "../../src/services/api";
import { COLORS, colorWithAlpha, normalizeMediaUrl } from "../../src/constants/config";
import { useSettings } from "../../src/context/SettingsContext";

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
};

function VideoPlayer({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (video) => {
    video.loop = true;
    video.muted = false;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  return <VideoView player={player} style={s.video} contentFit="cover" nativeControls />;
}

export default function PostDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors } = useSettings();
  const [post, setPost] = useState<Post | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) return;
    postsApi.get(id)
      .then(({ data }) => setPost(data))
      .catch((err) => setError(err.response?.data?.detail ?? "Post could not be loaded"))
      .finally(() => setLoading(false));
  }, [id]);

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

  return (
    <View style={s.container}>
      <VideoPlayer uri={videoUrl} />
      <View style={s.overlay}>
        <View style={s.userRow}>
          <View style={s.avatar}>
            <Text style={s.avatarText}>{post.username[0]?.toUpperCase()}</Text>
          </View>
          <View style={{ flex: 1 }}>
            <Text style={s.username}>@{post.username}</Text>
            <Text style={s.vibe}>{post.vibe_emoji} {post.vibe_prompt}</Text>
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
  error: { fontSize: 16 },
});
