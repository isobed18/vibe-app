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
import { useAuth } from "../../src/context/AuthContext";
import { battlesApi, postsApi, vibesApi } from "../../src/services/api";

type Vibe = { id: string; prompt_text: string; emoji: string | null; hours_remaining: number | null };
type PostMode = "none" | "custom" | "ranked";
type PostVisibility = "public" | "followers" | "private" | "queued";
type CustomBattle = {
  matchup_id: string;
  league_id: string;
  vibe_id: string;
  vibe_prompt?: string | null;
  vibe_emoji?: string | null;
  status: string;
  challenger_id: string;
  opponent_id: string;
  challenger_username?: string | null;
  opponent_username?: string | null;
  challenger_approved?: boolean;
  opponent_approved?: boolean;
  challenger_post?: unknown | null;
  opponent_post?: unknown | null;
};

const MODES: Array<{ key: PostMode; title: string; subtitle: string; icon: keyof typeof Ionicons.glyphMap }> = [
  { key: "none", title: "Normal", subtitle: "Feed postu — XP kazan", icon: "albums-outline" },
  { key: "custom", title: "Custom challenge", subtitle: "Arkadaşınla düello", icon: "people-outline" },
  { key: "ranked", title: "Global Ranked", subtitle: "Haftanın vibe'ı · RP kazan", icon: "trophy-outline" },
];

const VISIBILITIES: Array<{ key: PostVisibility; title: string; icon: keyof typeof Ionicons.glyphMap }> = [
  { key: "public", title: "Herkese açık", icon: "globe-outline" },
  { key: "followers", title: "Sadece takipçiler", icon: "people-outline" },
  { key: "private", title: "Gizli", icon: "lock-closed-outline" },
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
  const { user } = useAuth();
  const s = styles(colors);

  const [vibe, setVibe] = useState<Vibe | null>(null);
  const [customBattles, setCustomBattles] = useState<CustomBattle[]>([]);
  const [selectedCustomId, setSelectedCustomId] = useState<string | null>(null);
  const [videoUri, setVideoUri] = useState<string | null>(null);
  const [caption, setCaption] = useState("");
  const [postMode, setPostMode] = useState<PostMode>("none");
  const [visibility, setVisibility] = useState<PostVisibility>("public");
  const [attachVibe, setAttachVibe] = useState(false);
  const [rankedWaiting, setRankedWaiting] = useState(false);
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

  const loadCustomBattles = async () => {
    if (!user?.id) return;
    try {
      const { data } = await battlesApi.active();
      const items: CustomBattle[] = (Array.isArray(data) ? data : []).filter((b: CustomBattle) =>
        b.league_id === "CUSTOM_BATTLES" &&
        b.status === "pending" &&
        (b.challenger_id === user.id || b.opponent_id === user.id) &&
        !!b.challenger_approved &&
        !!b.opponent_approved &&
        !(b.challenger_id === user.id ? b.challenger_post : b.opponent_post)
      );
      setCustomBattles(items);
      setSelectedCustomId((current) =>
        current && items.some((b) => b.matchup_id === current) ? current : (items[0]?.matchup_id ?? null)
      );
    } catch {
      setCustomBattles([]);
      setSelectedCustomId(null);
    }
  };

  useEffect(() => {
    if (postMode === "custom") {
      loadCustomBattles();
    }
  }, [postMode, user?.id]);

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
    const isRanked = postMode === "ranked";
    const selectedCustom = customBattles.find((b) => b.matchup_id === selectedCustomId) ?? null;
    if (isRanked && !vibe) {
      showToast({ message: "Ranked için aktif haftalık vibe gerekli.", variant: "info" });
      return;
    }
    if (postMode === "custom" && !selectedCustom) {
      showToast({
        title: "Custom challenge seç",
        message: "Önce Battles ekranında davetin iki tarafça onaylanması gerekiyor.",
        variant: "info",
      });
      return;
    }

    try {
      setUploading(true);
      const formData = new FormData();
      // Ranked entries always need the weekly vibe. Normal/custom posts can
      // be freestyle shares, so omit vibe_id when no real vibe is selected.
      const useVibe = isRanked || attachVibe;
      if (useVibe && vibe) {
        formData.append("vibe_id", vibe.id);
      }
      if (postMode === "custom" && selectedCustom) {
        formData.append("league_id", selectedCustom.league_id);
        formData.append("vibe_id", selectedCustom.vibe_id);
      }
      formData.append("caption", caption);
      formData.append("visibility", isRanked || selectedCustom ? "queued" : visibility);
      formData.append("is_ranked", isRanked ? "true" : "false");
      appendVideo(formData, videoUri);
      const { data: post } = await postsApi.create(formData);

      // Ranked queue is entered server-side during post creation.
      const ranked = post.ranked ?? null;
      const matchedMatchupId = ranked?.status === "matched" ? ranked.matchup_id ?? null : null;

      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setLastCaption(caption);
      setLastMode(postMode);
      setEngagement(post.engagement ?? null);
      setRankedWaiting(isRanked && !matchedMatchupId);
      setVideoUri(null);
      setCaption("");
      if (isRanked && !matchedMatchupId) {
        celebrate({ kind: "post", title: "Sıraya girdin! ⚔️", subtitle: "Rakip bulununca postun yayınlanacak." });
      } else {
        celebrate({ kind: "post", title: "Outfit shared!", subtitle: "Your post is live." });
      }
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
    const isBattleMode = lastMode === "ranked" || lastMode === "custom";
    return (
      <ScrollView style={s.container} contentContainerStyle={s.doneContent}>
        <View style={s.successMotion}>
          <MotionAccent preset="sparkle" size={128} loop={false} />
          <Ionicons name={rankedWaiting ? "hourglass" : "checkmark-circle"} size={76} color={colors.success} style={s.successIcon} />
        </View>
        <Text style={s.doneTitle}>{rankedWaiting ? "Rakip aranıyor…" : lastMode === "custom" ? "Düello postu yüklendi" : "Outfit shared"}</Text>
        <Text style={s.doneSub}>
          {rankedWaiting
            ? "Postun eşleşme bulunana kadar gizli kalacak. Rakip bulununca bildirim ve VS ekranı gelecek!"
            : lastMode === "custom"
              ? "Custom battle postun oylama açılana kadar gizli kalacak. İki taraf post ve onay tamamlayınca Battles ekranında yayınlanır."
              : "Your post is live and ready for voting."}
        </Text>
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
        <TouchableOpacity style={[s.btn, s.secondaryBtn]} onPress={() => router.push(isBattleMode ? "/(tabs)/battles" : "/(tabs)/feed")}>
          <Text style={[s.btnText, { color: colors.text }]}>{isBattleMode ? "Go to Battles" : "Go to Feed"}</Text>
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
        {postMode === "ranked" && (
          <Text style={s.modeHint}>
            ⚔️ Ranked post eşleşme bulunana kadar gizli kalır, eşleşince otomatik herkese açılır ve bir daha değiştirilemez.
          </Text>
        )}
      </View>

      {postMode === "custom" && (
        <View style={s.section}>
          <View style={s.customHeader}>
            <Text style={s.label}>Upload bekleyen challenge</Text>
            <TouchableOpacity onPress={loadCustomBattles} hitSlop={8}>
              <Ionicons name="refresh" size={18} color={colors.primary} />
            </TouchableOpacity>
          </View>
          {customBattles.length ? (
            <View style={s.customList}>
              {customBattles.map((b) => {
                const opponent =
                  user?.id === b.challenger_id
                    ? b.opponent_username ?? "rakip"
                    : b.challenger_username ?? "rakip";
                const mineApproved = user?.id === b.challenger_id ? b.challenger_approved : b.opponent_approved;
                return (
                  <TouchableOpacity
                    key={b.matchup_id}
                    style={[s.customBattleChip, selectedCustomId === b.matchup_id && s.modeChipActive]}
                    onPress={() => setSelectedCustomId(b.matchup_id)}
                  >
                    <Ionicons name="flash" size={18} color={selectedCustomId === b.matchup_id ? colors.primary : colors.textMuted} />
                    <View style={{ flex: 1 }}>
                      <Text style={s.customBattleTitle} numberOfLines={1}>@{opponent}</Text>
                      <Text style={s.customBattleSub} numberOfLines={1}>
                        {b.vibe_emoji ?? "⚔️"} {b.vibe_prompt ?? "Custom battle"} · {mineApproved ? "onaylandı" : "onay bekliyor"}
                      </Text>
                    </View>
                    {selectedCustomId === b.matchup_id && <Ionicons name="checkmark-circle" size={18} color={colors.primary} />}
                  </TouchableOpacity>
                );
              })}
            </View>
          ) : (
            <Text style={s.modeHint}>
              Upload bekleyen custom challenge yok. Battles ekranında davet iki tarafça onaylanınca burada seçilebilir olur.
            </Text>
          )}
          <Text style={s.modeHint}>
            Custom battle videosu oylama açılana kadar feed'e düşmez; iki taraf post yükleyip onaylayınca public olur.
          </Text>
        </View>
      )}

      {postMode === "none" && (
        <View style={s.section}>
          <Text style={s.label}>Görünürlük</Text>
          <View style={{ flexDirection: "row", gap: 8 }}>
            {VISIBILITIES.map((v) => (
              <TouchableOpacity
                key={v.key}
                style={[s.visChip, visibility === v.key && s.modeChipActive]}
                onPress={() => setVisibility(v.key)}
              >
                <Ionicons name={v.icon} size={16} color={visibility === v.key ? colors.primary : colors.textMuted} />
                <Text style={[s.visChipText, visibility === v.key && { color: colors.primary }]}>{v.title}</Text>
              </TouchableOpacity>
            ))}
          </View>
          {vibe && (
            <TouchableOpacity style={s.attachVibeRow} onPress={() => setAttachVibe((a) => !a)}>
              <Ionicons
                name={attachVibe ? "checkbox" : "square-outline"}
                size={20}
                color={attachVibe ? colors.primary : colors.textMuted}
              />
              <Text style={s.attachVibeText}>Haftanın vibe'ı ile etiketle ({vibe.emoji} {vibe.prompt_text})</Text>
            </TouchableOpacity>
          )}
        </View>
      )}

      <TouchableOpacity
        style={[s.btn, (!videoUri || uploading || (postMode === "ranked" && !vibe) || (postMode === "custom" && !selectedCustomId)) && { opacity: 0.5 }]}
        onPress={submit}
        disabled={!videoUri || uploading || (postMode === "ranked" && !vibe) || (postMode === "custom" && !selectedCustomId)}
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
  modeHint: { color: colors.textMuted, fontSize: 12, marginTop: 10, lineHeight: 17 },
  customHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  customList: { gap: 8 },
  customBattleChip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    backgroundColor: colors.surface,
    borderRadius: 14,
    padding: 12,
    borderWidth: 1,
    borderColor: colors.border,
  },
  customBattleTitle: { color: colors.text, fontWeight: "900", fontSize: 14 },
  customBattleSub: { color: colors.textMuted, fontWeight: "700", fontSize: 12, marginTop: 2 },
  visChip: {
    flex: 1, alignItems: "center", gap: 4, backgroundColor: colors.surface,
    borderRadius: 12, paddingVertical: 12, borderWidth: 1, borderColor: colors.border,
  },
  visChipText: { color: colors.textMuted, fontSize: 11, fontWeight: "800" },
  attachVibeRow: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 14 },
  attachVibeText: { color: colors.text, fontSize: 13, fontWeight: "600", flex: 1 },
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
