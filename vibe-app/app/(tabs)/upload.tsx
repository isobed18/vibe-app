import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import * as ImagePicker from "expo-image-picker";
import { useRouter } from "expo-router";
import { VideoView, useVideoPlayer } from "expo-video";
import VSMatchAnimation from "../../src/components/VSMatchAnimation";
import { MotionAccent } from "../../src/components/ui/MotionAccent";
import { useCelebration } from "../../src/context/CelebrationContext";
import { useSettings } from "../../src/context/SettingsContext";
import { useToast } from "../../src/context/ToastContext";
import { battlesApi, postsApi, vibesApi } from "../../src/services/api";

type Vibe = { id: string; prompt_text: string; emoji: string | null; hours_remaining: number | null };
type PostMode = "none" | "custom" | "ranked";

const MODES: Array<{ key: PostMode; title: string; subtitle: string; icon: keyof typeof Ionicons.glyphMap }> = [
  { key: "none", title: "None", subtitle: "Normal feed post", icon: "albums-outline" },
  { key: "custom", title: "Custom challenge", subtitle: "Duel a friend after posting", icon: "people-outline" },
  { key: "ranked", title: "Global ranked", subtitle: "Queue for RP", icon: "trophy-outline" },
];

function SelectedMedia({ uri, onRemove }: { uri: string; onRemove: () => void }) {
  const { colors } = useSettings();
  const s = styles(colors);
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  return (
    <View style={s.selectedMedia}>
      <VideoView player={player} style={s.selectedPreview} contentFit="cover" nativeControls />
      <View style={{ flex: 1 }}>
        <Text style={s.selectedTitle}>Video selected</Text>
        <Text style={s.selectedName} numberOfLines={1}>{uri.split("/").pop() ?? "Selected video"}</Text>
      </View>
      <TouchableOpacity style={s.clearBtn} onPress={onRemove}>
        <Ionicons name="close-circle" size={24} color={colors.danger} />
      </TouchableOpacity>
    </View>
  );
}

export default function UploadScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const { showToast } = useToast();
  const { celebrate } = useCelebration();
  const s = styles(colors);

  const [vibe, setVibe] = useState<Vibe | null>(null);
  const [videoUri, setVideoUri] = useState<string | null>(null);
  const [caption, setCaption] = useState("");
  const [postMode, setPostMode] = useState<PostMode>("none");
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState(false);
  const [engagement, setEngagement] = useState<any>(null);
  const [lastCaption, setLastCaption] = useState("");
  const [lastMode, setLastMode] = useState<PostMode>("none");
  const [vsMatchupId, setVsMatchupId] = useState<string | null>(null);
  const [showVsAnimation, setShowVsAnimation] = useState(false);

  useEffect(() => {
    vibesApi.current().then(({ data }) => setVibe(data)).catch(() => {});
  }, []);

  const pickVideo = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      showToast({ title: "Permission denied", message: "Gallery access is needed to pick a video.", variant: "error" });
      return;
    }
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: "videos",
      allowsEditing: true,
      quality: 0.8,
      videoMaxDuration: 60,
    });
    if (!result.canceled && result.assets[0]) setVideoUri(result.assets[0].uri);
  };

  const recordVideo = async () => {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) {
      showToast({ title: "Camera permission denied", message: "Camera access is needed to record a video.", variant: "error" });
      return;
    }
    const result = await ImagePicker.launchCameraAsync({
      mediaTypes: "videos",
      allowsEditing: true,
      videoMaxDuration: 60,
    });
    if (!result.canceled && result.assets[0]) setVideoUri(result.assets[0].uri);
  };

  const appendVideo = (formData: FormData, uri: string) => {
    const filename = uri.split("/").pop() ?? "video.mp4";
    const ext = filename.split(".").pop() ?? "mp4";
    formData.append("video", { uri, name: filename, type: `video/${ext}` } as any);
  };

  const submit = async () => {
    if (!videoUri) {
      showToast({ message: "Pick or record a video first.", variant: "info" });
      return;
    }
    if (!vibe) {
      showToast({ message: "No active vibe this week.", variant: "info" });
      return;
    }

    try {
      setUploading(true);
      const formData = new FormData();
      formData.append("vibe_id", vibe.id);
      formData.append("caption", caption);
      formData.append("visibility", "public");
      appendVideo(formData, videoUri);
      const { data: post } = await postsApi.create(formData);

      let matchedMatchupId: string | null = null;
      if (postMode === "ranked") {
        try {
          const { data } = await battlesApi.rankedEnter(vibe.id, post.id);
          if (data?.status === "matched" && data.matchup_id) matchedMatchupId = data.matchup_id;
        } catch (err) {
          console.warn("Failed to enter ranked queue:", err);
        }
      }

      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setLastCaption(caption);
      setLastMode(postMode);
      setEngagement(post.engagement ?? null);
      setVideoUri(null);
      setCaption("");
      celebrate({ kind: "post", title: "Outfit shared!", subtitle: "Your post is live." });
      if (post.engagement?.xp_awarded > 0) {
        celebrate({ kind: "xp", title: `+${post.engagement.xp_awarded} XP`, subtitle: "Style progress updated." });
      }
      for (const ach of post.engagement?.achievements_unlocked ?? []) {
        celebrate({ kind: "badge", title: `${ach.emoji ?? "Badge"} ${ach.title ?? "Unlocked"}` });
      }

      if (matchedMatchupId) {
        setVsMatchupId(matchedMatchupId);
        setShowVsAnimation(true);
      } else {
        setDone(true);
      }
    } catch (err: any) {
      showToast({ title: "Upload failed", message: err.response?.data?.detail ?? "Something went wrong", variant: "error" });
    } finally {
      setUploading(false);
    }
  };

  const closeVs = () => {
    setShowVsAnimation(false);
    setVsMatchupId(null);
    setDone(true);
    router.push("/(tabs)/battles");
  };

  if (done) {
    const modeLabel = lastMode === "ranked" ? "Global ranked" : lastMode === "custom" ? "Custom challenge" : "Normal post";
    return (
      <ScrollView style={s.container} contentContainerStyle={s.doneContent}>
        <View style={s.successMotion}>
          <MotionAccent preset="sparkle" size={128} loop={false} />
          <Ionicons name="checkmark-circle" size={76} color={colors.success} style={s.successIcon} />
        </View>
        <Text style={s.doneTitle}>Outfit shared</Text>
        <Text style={s.doneSub}>Your post is live and ready for voting.</Text>
        <View style={s.overviewCard}>
          <Text style={s.overviewHeader}>Post details</Text>
          <Text style={s.overviewLine}>{vibe?.emoji} {vibe?.prompt_text}</Text>
          {lastCaption ? <Text style={s.overviewLine}>{lastCaption}</Text> : null}
          <Text style={s.overviewLine}>Mode: {modeLabel}</Text>
          {engagement?.xp_awarded ? <Text style={s.overviewLine}>+{engagement.xp_awarded} XP</Text> : null}
        </View>
        <TouchableOpacity style={s.btn} onPress={() => setDone(false)}>
          <Text style={s.btnText}>Post another outfit</Text>
        </TouchableOpacity>
        <TouchableOpacity style={[s.btn, s.secondaryBtn]} onPress={() => router.push(lastMode === "ranked" ? "/(tabs)/battles" : "/(tabs)/feed")}>
          <Text style={[s.btnText, { color: colors.text }]}>{lastMode === "ranked" ? "Go to Battles" : "Go to Feed"}</Text>
        </TouchableOpacity>
        <VSMatchAnimation visible={showVsAnimation} matchupId={vsMatchupId} onClose={closeVs} />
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
          {vibe.hours_remaining !== null && <Text style={s.vibeTime}>{vibe.hours_remaining.toFixed(0)}h left</Text>}
        </View>
      ) : (
        <View style={s.noVibe}>
          <Text style={s.noVibeText}>No active vibe right now.</Text>
        </View>
      )}

      <View style={s.section}>
        <Text style={s.label}>Video *</Text>
        {videoUri ? (
          <SelectedMedia uri={videoUri} onRemove={() => setVideoUri(null)} />
        ) : (
          <View style={s.videoPicker}>
            <TouchableOpacity style={s.videoBtn} onPress={recordVideo}>
              <Ionicons name="videocam" size={28} color={colors.primary} />
              <Text style={s.videoBtnText}>Record</Text>
            </TouchableOpacity>
            <View style={s.divider} />
            <TouchableOpacity style={s.videoBtn} onPress={pickVideo}>
              <Ionicons name="images" size={28} color={colors.primary} />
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
          placeholderTextColor={colors.textMuted}
          value={caption}
          onChangeText={setCaption}
          multiline
          maxLength={300}
        />
        <Text style={s.charCount}>{caption.length}/300</Text>
      </View>

      <View style={s.section}>
        <Text style={s.label}>Post mode</Text>
        <View style={s.modeGrid}>
          {MODES.map((mode) => (
            <TouchableOpacity
              key={mode.key}
              style={[s.modeChip, postMode === mode.key && s.modeChipActive]}
              onPress={() => setPostMode(mode.key)}
            >
              <Ionicons name={mode.icon} size={18} color={postMode === mode.key ? colors.primary : colors.textMuted} />
              <Text style={[s.modeTitle, postMode === mode.key && { color: colors.primary }]}>{mode.title}</Text>
              <Text style={s.modeSub}>{mode.subtitle}</Text>
            </TouchableOpacity>
          ))}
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
      <VSMatchAnimation visible={showVsAnimation} matchupId={vsMatchupId} onClose={closeVs} />
    </ScrollView>
  );
}

const styles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: { paddingTop: 52, paddingHorizontal: 20, paddingBottom: 14, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border },
  title: { color: colors.text, fontWeight: "900", fontSize: 22 },
  vibeBanner: { margin: 16, borderRadius: 14, padding: 16, backgroundColor: `${colors.primary}1A`, borderWidth: 1, borderColor: colors.primary, alignItems: "center" },
  vibeLabel: { color: colors.textMuted, fontSize: 11, marginBottom: 4 },
  vibePrompt: { color: colors.primary, fontWeight: "900", fontSize: 20 },
  vibeTime: { color: colors.textMuted, fontSize: 12, marginTop: 4 },
  noVibe: { margin: 16, borderRadius: 14, padding: 16, backgroundColor: colors.surface, alignItems: "center" },
  noVibeText: { color: colors.textMuted },
  section: { paddingHorizontal: 16, marginTop: 20 },
  label: { color: colors.text, fontWeight: "900", fontSize: 14, marginBottom: 8 },
  videoPicker: { flexDirection: "row", backgroundColor: colors.surface, borderRadius: 14, overflow: "hidden", borderWidth: 1, borderColor: colors.border },
  videoBtn: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32, gap: 8 },
  videoBtnText: { color: colors.primary, fontWeight: "800" },
  divider: { width: 1, backgroundColor: colors.border },
  selectedMedia: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: colors.surface, borderRadius: 14, padding: 12, borderWidth: 1, borderColor: colors.border },
  selectedPreview: { width: 86, height: 112, borderRadius: 12, backgroundColor: "#050505", overflow: "hidden" },
  selectedTitle: { color: colors.text, fontWeight: "800", fontSize: 14 },
  selectedName: { color: colors.textMuted, fontSize: 12, marginTop: 3 },
  clearBtn: { padding: 4 },
  input: { backgroundColor: colors.surface, borderRadius: 12, padding: 14, color: colors.text, borderWidth: 1, borderColor: colors.border, height: 90, textAlignVertical: "top" },
  charCount: { color: colors.textMuted, fontSize: 11, textAlign: "right", marginTop: 4 },
  modeGrid: { gap: 10 },
  modeChip: { backgroundColor: colors.surface, borderRadius: 14, padding: 14, borderWidth: 1, borderColor: colors.border },
  modeChipActive: { borderColor: colors.primary, backgroundColor: `${colors.primary}14` },
  modeTitle: { color: colors.text, fontWeight: "900", fontSize: 14, marginTop: 6 },
  modeSub: { color: colors.textMuted, fontSize: 12, marginTop: 2 },
  btn: { flexDirection: "row", backgroundColor: colors.primary, margin: 16, marginTop: 24, borderRadius: 10, padding: 16, justifyContent: "center", alignItems: "center" },
  btnText: { color: "#fff", fontWeight: "900", fontSize: 16 },
  doneContent: { flexGrow: 1, alignItems: "center", justifyContent: "center", padding: 20 },
  successMotion: { width: 132, height: 112, alignItems: "center", justifyContent: "center" },
  successIcon: { position: "absolute" },
  doneTitle: { color: colors.text, fontSize: 24, fontWeight: "900", marginTop: 16 },
  doneSub: { color: colors.textMuted, fontSize: 14, marginTop: 6, marginBottom: 20, textAlign: "center" },
  overviewCard: { width: "100%", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 16, marginBottom: 12 },
  overviewHeader: { color: colors.text, fontWeight: "900", fontSize: 16, marginBottom: 10 },
  overviewLine: { color: colors.textMuted, fontSize: 13, marginTop: 5 },
  secondaryBtn: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, marginTop: 0 },
});
