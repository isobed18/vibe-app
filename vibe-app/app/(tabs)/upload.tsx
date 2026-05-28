import React, { useEffect, useState } from "react";
import * as Haptics from "expo-haptics";
import {
  ActivityIndicator,
  Alert,
  Image,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as ImagePicker from "expo-image-picker";
import { COLORS } from "../../src/constants/config";
import { leaguesApi, postsApi, vibeCheckApi, vibesApi, battlesApi } from "../../src/services/api";

type Vibe = { id: string; prompt_text: string; emoji: string | null; hours_remaining: number | null };
type League = { id: string; name: string };
type AiReview = {
  model_review?: {
    top_vibes?: { vibe: string; confidence: number }[];
    similar_images?: { path: string; vibe: string; similarity: number }[];
  };
  frames?: {
    index: number;
    timestamp_sec: number;
    raw_preview_b64?: string;
    processed_preview_b64?: string;
  }[];
  vlm_review?: {
    vibe_score?: number;
    detected_vibe?: string;
    summary?: string;
    suggestions?: string[];
    error?: string;
  };
  top_vibes?: { vibe: string; confidence: number }[];
  vlm_feedback?: AiReview["vlm_review"];
  preprocessing?: string;
  elapsed_ms?: number;
};

function SelectedMedia({
  icon,
  title,
  subtitle,
  onPress,
  onRemove,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  subtitle: string;
  onPress?: () => void;
  onRemove?: () => void;
}) {
  return (
    <TouchableOpacity style={s.selectedMedia} onPress={onPress} disabled={!onPress}>
      <Ionicons name={icon} size={30} color={COLORS.primary} />
      <View style={{ flex: 1 }}>
        <Text style={s.selectedTitle}>{title}</Text>
        <Text style={s.selectedName} numberOfLines={1}>{subtitle}</Text>
      </View>
      {onRemove && (
        <TouchableOpacity style={s.clearBtn} onPress={onRemove}>
          <Ionicons name="close-circle" size={24} color={COLORS.danger} />
        </TouchableOpacity>
      )}
    </TouchableOpacity>
  );
}

export default function UploadScreen() {
  const [vibe, setVibe] = useState<Vibe | null>(null);
  const [myLeagues, setMyLeagues] = useState<League[]>([]);
  const [videoUri, setVideoUri] = useState<string | null>(null);
  const [submittedVideoUri, setSubmittedVideoUri] = useState<string | null>(null);
  const [caption, setCaption] = useState("");
  const [isPublic, setIsPublic] = useState(true);
  const [isRanked, setIsRanked] = useState(false);
  const [selectedLeague, setSelectedLeague] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [review, setReview] = useState<AiReview | null>(null);
  const [reviewError, setReviewError] = useState("");

  useEffect(() => {
    vibesApi.current().then(({ data }) => setVibe(data)).catch(() => {});
    leaguesApi.list({ my_leagues: true }).then(({ data }) => setMyLeagues(data)).catch(() => {});
  }, []);

  const pickVideo = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return Alert.alert("Permission denied");

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: "videos",
      allowsEditing: true,
      quality: 0.8,
      videoMaxDuration: 60,
    });

    if (!result.canceled && result.assets[0]) {
      setVideoUri(result.assets[0].uri);
    }
  };

  const recordVideo = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return Alert.alert("Camera permission denied");

    const result = await ImagePicker.launchCameraAsync({
      mediaTypes: "videos",
      allowsEditing: true,
      videoMaxDuration: 60,
    });

    if (!result.canceled && result.assets[0]) {
      setVideoUri(result.assets[0].uri);
    }
  };

  const appendFile = (
    formData: FormData,
    field: string,
    uri: string,
    fallbackName: string,
    mediaType: "image" | "video"
  ) => {
    const filename = uri.split("/").pop() ?? fallbackName;
    const ext = filename.split(".").pop() ?? (mediaType === "image" ? "jpg" : "mp4");
    const subtype = ext === "jpg" ? "jpeg" : ext;
    formData.append(field, {
      uri,
      name: filename,
      type: `${mediaType}/${subtype}`,
    } as any);
  };

  const submit = async () => {
    if (!videoUri) return Alert.alert("Pick or record a video first");
    if (!vibe) return Alert.alert("No active vibe this week");

    try {
      setUploading(true);
      const formData = new FormData();
      formData.append("vibe_id", vibe.id);
      formData.append("caption", caption);
      formData.append("visibility", isPublic ? "public" : "league_only");
      if (selectedLeague) formData.append("league_id", selectedLeague);
      appendFile(formData, "video", videoUri, "video.mp4", "video");

      const { data: post } = await postsApi.create(formData);
      // Ranked entry is now automatic on post creation (content-service → league-service).
      // If user explicitly enabled ranked, also try the direct path as a fallback.
      if (isRanked) {
        try { await battlesApi.rankedEnter(vibe.id, post.id); } catch { /* handled server-side */ }
      }
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setSubmittedVideoUri(videoUri);
      setDone(true);
      setVideoUri(null);
      setCaption("");
      setReview(null);
      setReviewError("");
    } catch (err: any) {
      Alert.alert("Upload failed", err.response?.data?.detail ?? "Something went wrong");
    } finally {
      setUploading(false);
    }
  };

  const requestAiReview = async () => {
    if (!submittedVideoUri) {
      Alert.alert("Video unavailable", "Pick or record the outfit video again before running AI review.");
      return;
    }
    if (!vibe) return Alert.alert("No active vibe");

    try {
      setReviewing(true);
      setReviewError("");
      const formData = new FormData();
      appendFile(formData, "video", submittedVideoUri, "outfit.mp4", "video");
      formData.append("include_vlm", "true");
      formData.append("frame_count", "3");
      formData.append("requested_vibe", `${vibe.emoji ?? ""} ${vibe.prompt_text}`.trim());
      const { data } = await vibeCheckApi.checkVideo(formData);
      setReview(data);
    } catch (err: any) {
      setReviewError(err.response?.data?.detail ?? err.response?.data?.vlm_feedback?.error ?? "AI review failed");
    } finally {
      setReviewing(false);
    }
  };

  if (done) {
    const nearest = review?.model_review?.top_vibes?.[0] ?? review?.top_vibes?.[0];
    const vlm = review?.vlm_review ?? review?.vlm_feedback;

    return (
      <ScrollView style={s.container} contentContainerStyle={s.doneContent}>
        <Ionicons name="checkmark-circle" size={76} color={COLORS.success} />
        <Text style={s.doneTitle}>Post submitted</Text>
        <Text style={s.doneSub}>It is saved to your profile and visible in the feed.</Text>

        <View style={s.reviewBox}>
          <Text style={s.reviewTitle}>AI review</Text>
          <Text style={s.reviewSub}>
            Samples 3 video frames, applies FASHN Gaussian masking, then runs model and VLM review separately.
          </Text>

          <TouchableOpacity
            style={[s.btn, (!submittedVideoUri || reviewing) && { opacity: 0.55 }]}
            onPress={requestAiReview}
            disabled={!submittedVideoUri || reviewing}
          >
            {reviewing ? <ActivityIndicator color="#fff" /> : <Text style={s.btnText}>Run AI review</Text>}
          </TouchableOpacity>

          {reviewError ? <Text style={s.errorText}>{reviewError}</Text> : null}
          {nearest && (
            <Text style={s.resultLine}>
              Model nearest style: {nearest.vibe.replaceAll("_", " ")} ({Math.round(nearest.confidence * 100)}%)
            </Text>
          )}
          {vlm && !vlm.error && (
            <View style={s.resultPanel}>
              <Text style={s.scoreText}>{vlm.vibe_score ?? 0}/100</Text>
              <Text style={s.resultLine}>Detected vibe: {vlm.detected_vibe || "unknown"}</Text>
              <Text style={s.resultBody}>{vlm.summary}</Text>
              {vlm.suggestions?.slice(0, 2).map((item) => (
                <Text key={item} style={s.resultBullet}>- {item}</Text>
              ))}
            </View>
          )}
          {review?.frames?.length ? (
            <View style={s.frameGrid}>
              {review.frames.map((frame) => (
                <View key={frame.index} style={s.frameCard}>
                  <Text style={s.frameLabel}>Frame {frame.index} · {frame.timestamp_sec.toFixed(1)}s</Text>
                  {frame.processed_preview_b64 ? (
                    <Image
                      style={s.frameImage}
                      source={{ uri: `data:image/jpeg;base64,${frame.processed_preview_b64}` }}
                    />
                  ) : null}
                </View>
              ))}
            </View>
          ) : null}
          {vlm?.error ? <Text style={s.errorText}>{vlm.error}</Text> : null}
        </View>

        <TouchableOpacity
          style={s.btn}
          onPress={() => {
            setDone(false);
            setReview(null);
            setReviewError("");
            setSubmittedVideoUri(null);
          }}
        >
          <Text style={s.btnText}>Post another</Text>
        </TouchableOpacity>
      </ScrollView>
    );
  }

  return (
    <ScrollView style={s.container} contentContainerStyle={{ paddingBottom: 40 }}>
      <View style={s.header}>
        <Text style={s.title}>Post your outfit</Text>
      </View>

      {vibe ? (
        <View style={s.vibeBanner}>
          <Text style={s.vibeLabel}>This week's vibe</Text>
          <Text style={s.vibePrompt}>{vibe.emoji} {vibe.prompt_text}</Text>
          {vibe.hours_remaining !== null && (
            <Text style={s.vibeTime}>{vibe.hours_remaining.toFixed(0)}h to post</Text>
          )}
        </View>
      ) : (
        <View style={s.noVibe}>
          <Text style={s.noVibeText}>No active vibe right now. Check back later.</Text>
        </View>
      )}

      <View style={s.section}>
        <Text style={s.label}>Video *</Text>
        {videoUri ? (
          <SelectedMedia
            icon="film-outline"
            title="Video selected"
            subtitle={videoUri.split("/").pop() ?? "Selected video"}
            onRemove={() => setVideoUri(null)}
          />
        ) : (
          <View style={s.videoPicker}>
            <TouchableOpacity style={s.videoBtn} onPress={recordVideo}>
              <Ionicons name="videocam" size={28} color={COLORS.primary} />
              <Text style={s.videoBtnText}>Record</Text>
            </TouchableOpacity>
            <View style={s.divider} />
            <TouchableOpacity style={s.videoBtn} onPress={pickVideo}>
              <Ionicons name="images" size={28} color={COLORS.primary} />
              <Text style={s.videoBtnText}>Gallery</Text>
            </TouchableOpacity>
          </View>
        )}
      </View>

      <View style={s.section}>
        <Text style={s.label}>Caption</Text>
        <TextInput
          style={s.input}
          placeholder="Say something about your fit..."
          placeholderTextColor={COLORS.textMuted}
          value={caption}
          onChangeText={setCaption}
          multiline
          maxLength={300}
        />
        <Text style={s.charCount}>{caption.length}/300</Text>
      </View>

      <View style={s.section}>
        <Text style={s.label}>League (optional)</Text>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 8 }}>
          <TouchableOpacity
            style={[s.leagueChip, selectedLeague === null && s.leagueChipActive]}
            onPress={() => setSelectedLeague(null)}
          >
            <Text style={[s.leagueChipText, selectedLeague === null && { color: COLORS.primary }]}>None</Text>
          </TouchableOpacity>
          {myLeagues.map((league) => (
            <TouchableOpacity
              key={league.id}
              style={[s.leagueChip, selectedLeague === league.id && s.leagueChipActive]}
              onPress={() => setSelectedLeague(league.id)}
            >
              <Text style={[s.leagueChipText, selectedLeague === league.id && { color: COLORS.primary }]}>
                {league.name}
              </Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      <View style={s.section}>
        <View style={s.row}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={s.label}>⚡ Ranked Battle</Text>
            <Text style={s.sublabel}>Eşleşme sırasına girip ELO kazan</Text>
          </View>
          <Switch
            value={isRanked}
            onValueChange={setIsRanked}
            trackColor={{ false: COLORS.border, true: COLORS.accent }}
            thumbColor="#fff"
          />
        </View>
      </View>

      <View style={s.section}>
        <View style={s.row}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={s.label}>Public feed</Text>
            <Text style={s.sublabel}>Others outside your league can see and rate this</Text>
          </View>
          <Switch
            value={isPublic}
            onValueChange={setIsPublic}
            trackColor={{ false: COLORS.border, true: COLORS.primary }}
            thumbColor="#fff"
          />
        </View>
      </View>

      <TouchableOpacity
        style={[s.btn, (!videoUri || !vibe || uploading) && { opacity: 0.5 }]}
        onPress={submit}
        disabled={!videoUri || !vibe || uploading}
      >
        {uploading ? (
          <ActivityIndicator color="#fff" />
        ) : (
          <>
            <Ionicons name="cloud-upload-outline" size={20} color="#fff" style={{ marginRight: 8 }} />
            <Text style={s.btnText}>Submit outfit</Text>
          </>
        )}
      </TouchableOpacity>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  container: { flex: 1, backgroundColor: COLORS.bg },
  header: {
    paddingTop: 52,
    paddingHorizontal: 20,
    paddingBottom: 14,
    backgroundColor: COLORS.surface,
    borderBottomWidth: 1,
    borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 22 },
  vibeBanner: {
    margin: 16,
    borderRadius: 14,
    padding: 16,
    backgroundColor: "rgba(168,85,247,0.1)",
    borderWidth: 1,
    borderColor: COLORS.primary,
    alignItems: "center",
  },
  vibeLabel: { color: COLORS.textMuted, fontSize: 11, marginBottom: 4 },
  vibePrompt: { color: COLORS.primary, fontWeight: "700", fontSize: 20 },
  vibeTime: { color: COLORS.textMuted, fontSize: 12, marginTop: 4 },
  noVibe: { margin: 16, borderRadius: 14, padding: 16, backgroundColor: COLORS.surface, alignItems: "center" },
  noVibeText: { color: COLORS.textMuted },
  section: { paddingHorizontal: 16, marginTop: 20 },
  label: { color: COLORS.text, fontWeight: "700", fontSize: 14, marginBottom: 8 },
  sublabel: { color: COLORS.textMuted, fontSize: 12 },
  videoPicker: {
    flexDirection: "row",
    backgroundColor: COLORS.surface,
    borderRadius: 14,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  videoBtn: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32, gap: 8 },
  videoBtnText: { color: COLORS.primary, fontWeight: "600" },
  divider: { width: 1, backgroundColor: COLORS.border },
  selectedMedia: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: COLORS.surface,
    borderRadius: 14,
    padding: 16,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  selectedTitle: { color: COLORS.text, fontWeight: "700", fontSize: 14 },
  selectedName: { color: COLORS.textMuted, fontSize: 12, marginTop: 3 },
  clearBtn: { padding: 4 },
  input: {
    backgroundColor: COLORS.surface,
    borderRadius: 12,
    padding: 14,
    color: COLORS.text,
    borderWidth: 1,
    borderColor: COLORS.border,
    height: 90,
    textAlignVertical: "top",
  },
  charCount: { color: COLORS.textMuted, fontSize: 11, textAlign: "right", marginTop: 4 },
  leagueChip: {
    backgroundColor: COLORS.surface,
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 8,
    marginRight: 8,
    borderWidth: 1,
    borderColor: COLORS.border,
  },
  leagueChipActive: { borderColor: COLORS.primary, backgroundColor: "rgba(168,85,247,0.1)" },
  leagueChipText: { color: COLORS.textMuted, fontWeight: "600" },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  btn: {
    flexDirection: "row",
    backgroundColor: COLORS.primary,
    margin: 16,
    marginTop: 24,
    borderRadius: 8,
    padding: 16,
    justifyContent: "center",
    alignItems: "center",
  },
  btnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  doneContent: { flexGrow: 1, alignItems: "center", justifyContent: "center", padding: 20 },
  doneTitle: { color: COLORS.text, fontSize: 24, fontWeight: "800", marginTop: 16 },
  doneSub: { color: COLORS.textMuted, fontSize: 14, marginTop: 6, marginBottom: 20, textAlign: "center" },
  reviewBox: {
    width: "100%",
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.border,
    borderRadius: 8,
    padding: 16,
    marginTop: 8,
  },
  reviewTitle: { color: COLORS.text, fontWeight: "800", fontSize: 18 },
  reviewSub: { color: COLORS.textMuted, fontSize: 13, marginTop: 4 },
  secondaryBtn: {
    borderWidth: 1,
    borderColor: COLORS.primary,
    borderRadius: 8,
    padding: 12,
    alignItems: "center",
  },
  secondaryText: { color: COLORS.primary, fontWeight: "700" },
  resultPanel: { marginTop: 12, gap: 6 },
  scoreText: { color: COLORS.primary, fontWeight: "900", fontSize: 28 },
  resultLine: { color: COLORS.text, fontWeight: "700", marginTop: 10 },
  resultBody: { color: COLORS.textMuted, fontSize: 13, lineHeight: 18 },
  resultBullet: { color: COLORS.textMuted, fontSize: 13, lineHeight: 18 },
  frameGrid: { marginTop: 14, gap: 10 },
  frameCard: {
    backgroundColor: COLORS.bg,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: COLORS.border,
    overflow: "hidden",
  },
  frameLabel: { color: COLORS.textMuted, fontSize: 12, fontWeight: "700", padding: 8 },
  frameImage: { width: "100%", aspectRatio: 0.75, backgroundColor: COLORS.border },
  errorText: { color: COLORS.danger, marginTop: 10, fontSize: 13 },
});
