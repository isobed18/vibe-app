import React, { useEffect, useState } from "react";
import * as Haptics from "expo-haptics";
import {
  ActivityIndicator,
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
import { useRouter } from "expo-router";
import { leaguesApi, postsApi, vibesApi, battlesApi } from "../../src/services/api";
import VSMatchAnimation from "../../src/components/VSMatchAnimation";
import { MotionAccent } from "../../src/components/ui/MotionAccent";
import { useSettings } from "../../src/context/SettingsContext";
import { useToast } from "../../src/context/ToastContext";
import { useCelebration } from "../../src/context/CelebrationContext";

type Vibe = { id: string; prompt_text: string; emoji: string | null; hours_remaining: number | null };
type League = { id: string; name: string };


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
  const { colors } = useSettings();
  const s = getStyles(colors);
  return (
    <TouchableOpacity style={s.selectedMedia} onPress={onPress} disabled={!onPress}>
      <Ionicons name={icon} size={30} color={colors.primary} />
      <View style={{ flex: 1 }}>
        <Text style={s.selectedTitle}>{title}</Text>
        <Text style={s.selectedName} numberOfLines={1}>{subtitle}</Text>
      </View>
      {onRemove && (
        <TouchableOpacity style={s.clearBtn} onPress={onRemove}>
          <Ionicons name="close-circle" size={24} color={colors.danger} />
        </TouchableOpacity>
      )}
    </TouchableOpacity>
  );
}

export default function UploadScreen() {
  const router = useRouter();
  const { colors } = useSettings();
  const { showToast } = useToast();
  const { celebrate } = useCelebration();
  const s = getStyles(colors);
  const [engagement, setEngagement] = useState<any>(null);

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
  const [vsMatchupId, setVsMatchupId] = useState<string | null>(null);
  const [showVsAnimation, setShowVsAnimation] = useState(false);
  
  const [lastUploadedCaption, setLastUploadedCaption] = useState("");
  const [lastUploadedVisibility, setLastUploadedVisibility] = useState("");
  const [lastUploadedIsRanked, setLastUploadedIsRanked] = useState(false);
  const [lastUploadedLeagueName, setLastUploadedLeagueName] = useState("");

  useEffect(() => {
    vibesApi.current().then(({ data }) => setVibe(data)).catch(() => {});
    leaguesApi.list({ my_leagues: true }).then(({ data }) => setMyLeagues(data)).catch(() => {});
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

    if (!result.canceled && result.assets[0]) {
      setVideoUri(result.assets[0].uri);
    }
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

  const handleVsClose = () => {
    setShowVsAnimation(false);
    setVsMatchupId(null);
    setDone(true);
    router.push("/(tabs)/battles");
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
      formData.append("visibility", isPublic ? "public" : "league_only");
      if (selectedLeague) formData.append("league_id", selectedLeague);
      appendFile(formData, "video", videoUri, "video.mp4", "video");

      const { data: post } = await postsApi.create(formData);
      
      let matchedMatchupId: string | null = null;
      if (isPublic || isRanked) {
        try {
          const { data: queueResult } = await battlesApi.rankedEnter(vibe.id, post.id);
          if (queueResult?.status === "matched" && queueResult.matchup_id) {
            matchedMatchupId = queueResult.matchup_id;
          }
        } catch (e) {
          console.warn("Failed to enter/check ranked queue:", e);
        }
      }

      const leagueName = selectedLeague ? myLeagues.find(l => l.id === selectedLeague)?.name || "League" : "";
      setLastUploadedCaption(caption);
      setLastUploadedVisibility(isPublic ? "Public Feed" : "League Only");
      setLastUploadedIsRanked(isRanked);
      setLastUploadedLeagueName(leagueName);

      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setSubmittedVideoUri(videoUri);
      setVideoUri(null);
      setCaption("");

      // Instant feedback: celebrate the share, the XP, and any badge unlocks.
      const eng = post.engagement ?? null;
      setEngagement(eng);
      celebrate({ kind: "post", title: "Kombin paylaşıldı! ✨", subtitle: "Postun yayında." });
      if (eng?.counted_today && eng?.xp_awarded > 0) {
        celebrate({
          kind: "xp",
          title: `+${eng.xp_awarded} XP`,
          subtitle: eng.post_streak > 1 ? `🔥 ${eng.post_streak} günlük seri` : undefined,
        });
      }
      if (eng?.counted_today && eng?.saves_used_now > 0) {
        celebrate({
          kind: "streak",
          title: "Serin kurtarıldı! 🧊",
          subtitle: `Bu hafta ${eng.saves_remaining} jokerin kaldı.`,
        });
      }
      for (const ach of eng?.achievements_unlocked ?? []) {
        celebrate({
          kind: "badge",
          title: `${ach.emoji ?? "🏅"} ${ach.title ?? "Yeni rozet!"}`,
          subtitle: ach.xp_reward ? `Rozet açıldı · +${ach.xp_reward} XP` : "Rozet açıldı",
        });
      }

      if (matchedMatchupId) {
        setVsMatchupId(matchedMatchupId);
        setShowVsAnimation(true);
      } else {
        setDone(true);
      }
    } catch (err: any) {
      showToast({
        title: "Upload failed",
        message: err.response?.data?.detail ?? "Something went wrong",
        variant: "error",
      });
    } finally {
      setUploading(false);
    }
  };



  if (done) {
    return (
      <ScrollView style={s.container} contentContainerStyle={s.doneContent}>
        <View style={s.successMotion}>
          <MotionAccent preset="sparkle" size={128} loop={false} />
          <Ionicons name="checkmark-circle" size={76} color={colors.success} style={s.successIcon} />
        </View>
        <Text style={s.doneTitle}>Outfit Shared! ✨</Text>
        <Text style={s.doneSub}>Your post has been successfully submitted and is now live.</Text>

        <View style={s.overviewCard}>
          <Text style={s.overviewHeader}>Post Details</Text>
          
          <View style={s.overviewRow}>
            <Text style={s.overviewLabel}>Active Vibe:</Text>
            <Text style={s.overviewValue}>{vibe?.emoji} {vibe?.prompt_text}</Text>
          </View>
          
          {lastUploadedCaption ? (
            <View style={s.overviewRow}>
              <Text style={s.overviewLabel}>Caption:</Text>
              <Text style={s.overviewValue} numberOfLines={2}>{lastUploadedCaption}</Text>
            </View>
          ) : null}

          <View style={s.overviewRow}>
            <Text style={s.overviewLabel}>Visibility:</Text>
            <Text style={s.overviewValue}>
              {lastUploadedVisibility} 
              {lastUploadedLeagueName ? ` (${lastUploadedLeagueName})` : ""}
            </Text>
          </View>

          <View style={s.overviewRow}>
            <Text style={s.overviewLabel}>Mode:</Text>
            <Text style={s.overviewValue}>
              {lastUploadedIsRanked ? "⚡ Ranked Battle (Queueing)" : "Standard Post"}
            </Text>
          </View>

          {engagement?.counted_today && engagement?.xp_awarded > 0 && (
            <View style={s.overviewRow}>
              <Text style={s.overviewLabel}>Ödüller:</Text>
              <Text style={s.overviewValue}>
                +{engagement.xp_awarded} XP
                {engagement.post_streak > 0 ? ` · 🔥 ${engagement.post_streak} günlük seri` : ""}
              </Text>
            </View>
          )}
        </View>

        <View style={s.feedbackCard}>
          <Ionicons name="sparkles-outline" size={24} color={colors.primary} />
          <View style={{ flex: 1 }}>
            <Text style={s.feedbackTitle}>Instant Feedback</Text>
            <Text style={s.feedbackText}>
              {lastUploadedIsRanked
                ? "You have entered the matchmaking queue. When another user submits their outfit, you'll be matched for a head-to-head battle!"
                : "Your post is now visible on the social feed. Other members of the community can vote on it to help you earn style XP!"}
            </Text>
          </View>
        </View>

        <View style={{ gap: 12, width: "100%", marginTop: 16, paddingHorizontal: 16 }}>
          <TouchableOpacity
            style={[s.btn, { margin: 0 }]}
            onPress={() => {
              setDone(false);
              setSubmittedVideoUri(null);
            }}
          >
            <Text style={s.btnText}>Post Another Outfit</Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[s.btn, { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, margin: 0 }]}
            onPress={() => {
              setDone(false);
              setSubmittedVideoUri(null);
              router.push("/(tabs)/feed");
            }}
          >
            <Text style={[s.btnText, { color: colors.text }]}>Go to Feed</Text>
          </TouchableOpacity>
        </View>

        <VSMatchAnimation
          visible={showVsAnimation}
          matchupId={vsMatchupId}
          onClose={handleVsClose}
        />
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
        <Text style={s.label}>League (optional)</Text>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 8 }}>
          <TouchableOpacity
            style={[s.leagueChip, selectedLeague === null && s.leagueChipActive]}
            onPress={() => setSelectedLeague(null)}
          >
            <Text style={[s.leagueChipText, selectedLeague === null && { color: colors.primary }]}>None</Text>
          </TouchableOpacity>
          {myLeagues.map((league) => (
            <TouchableOpacity
              key={league.id}
              style={[s.leagueChip, selectedLeague === league.id && s.leagueChipActive]}
              onPress={() => setSelectedLeague(league.id)}
            >
              <Text style={[s.leagueChipText, selectedLeague === league.id && { color: colors.primary }]}>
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
            trackColor={{ false: colors.border, true: colors.accent }}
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
            trackColor={{ false: colors.border, true: colors.primary }}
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
      <VSMatchAnimation
        visible={showVsAnimation}
        matchupId={vsMatchupId}
        onClose={handleVsClose}
      />
    </ScrollView>
  );
}

const getStyles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    paddingTop: 52,
    paddingHorizontal: 20,
    paddingBottom: 14,
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "800", fontSize: 22 },
  vibeBanner: {
    margin: 16,
    borderRadius: 14,
    padding: 16,
    backgroundColor: `${colors.primary}1A`,
    borderWidth: 1,
    borderColor: colors.primary,
    alignItems: "center",
  },
  vibeLabel: { color: colors.textMuted, fontSize: 11, marginBottom: 4 },
  vibePrompt: { color: colors.primary, fontWeight: "700", fontSize: 20 },
  vibeTime: { color: colors.textMuted, fontSize: 12, marginTop: 4 },
  noVibe: { margin: 16, borderRadius: 14, padding: 16, backgroundColor: colors.surface, alignItems: "center" },
  noVibeText: { color: colors.textMuted },
  section: { paddingHorizontal: 16, marginTop: 20 },
  label: { color: colors.text, fontWeight: "700", fontSize: 14, marginBottom: 8 },
  sublabel: { color: colors.textMuted, fontSize: 12 },
  videoPicker: {
    flexDirection: "row",
    backgroundColor: colors.surface,
    borderRadius: 14,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: colors.border,
  },
  videoBtn: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32, gap: 8 },
  videoBtnText: { color: colors.primary, fontWeight: "600" },
  divider: { width: 1, backgroundColor: colors.border },
  selectedMedia: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    backgroundColor: colors.surface,
    borderRadius: 14,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  selectedTitle: { color: colors.text, fontWeight: "700", fontSize: 14 },
  selectedName: { color: colors.textMuted, fontSize: 12, marginTop: 3 },
  clearBtn: { padding: 4 },
  input: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    padding: 14,
    color: colors.text,
    borderWidth: 1,
    borderColor: colors.border,
    height: 90,
    textAlignVertical: "top",
  },
  charCount: { color: colors.textMuted, fontSize: 11, textAlign: "right", marginTop: 4 },
  leagueChip: {
    backgroundColor: colors.surface,
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 8,
    marginRight: 8,
    borderWidth: 1,
    borderColor: colors.border,
  },
  leagueChipActive: { borderColor: colors.primary, backgroundColor: `${colors.primary}1A` },
  leagueChipText: { color: colors.textMuted, fontWeight: "600" },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  btn: {
    flexDirection: "row",
    backgroundColor: colors.primary,
    margin: 16,
    marginTop: 24,
    borderRadius: 8,
    padding: 16,
    justifyContent: "center",
    alignItems: "center",
  },
  btnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  doneContent: { flexGrow: 1, alignItems: "center", justifyContent: "center", padding: 20 },
  successMotion: {
    width: 132,
    height: 112,
    alignItems: "center",
    justifyContent: "center",
  },
  successIcon: {
    position: "absolute",
  },
  doneTitle: { color: colors.text, fontSize: 24, fontWeight: "800", marginTop: 16 },
  doneSub: { color: colors.textMuted, fontSize: 14, marginTop: 6, marginBottom: 20, textAlign: "center" },
  overviewCard: {
    width: "100%",
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 14,
    padding: 16,
    marginBottom: 16,
  },
  overviewHeader: {
    color: colors.text,
    fontWeight: "800",
    fontSize: 16,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    paddingBottom: 8,
  },
  overviewRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 6,
  },
  overviewLabel: {
    color: colors.textMuted,
    fontSize: 13,
    fontWeight: "600",
  },
  overviewValue: {
    color: colors.text,
    fontSize: 13,
    fontWeight: "700",
  },
  feedbackCard: {
    flexDirection: "row",
    gap: 12,
    width: "100%",
    backgroundColor: `${colors.primary}0F`,
    borderWidth: 1,
    borderColor: `${colors.primary}33`,
    borderRadius: 14,
    padding: 16,
    marginBottom: 16,
  },
  feedbackTitle: {
    color: colors.primary,
    fontWeight: "800",
    fontSize: 15,
  },
  feedbackText: {
    color: colors.textMuted,
    fontSize: 12,
    lineHeight: 18,
    marginTop: 4,
  },
});
