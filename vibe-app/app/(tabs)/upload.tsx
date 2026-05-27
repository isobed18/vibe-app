import React, { useState, useEffect } from "react";
import {
  View, Text, TouchableOpacity, StyleSheet, Alert,
  ActivityIndicator, TextInput, ScrollView, Switch,
} from "react-native";
import * as ImagePicker from "expo-image-picker";
import { postsApi, vibesApi, leaguesApi } from "../../src/services/api";
import { COLORS } from "../../src/constants/config";
import { Ionicons } from "@expo/vector-icons";

type Vibe = { id: string; prompt_text: string; emoji: string | null; hours_remaining: number | null };
type League = { id: string; name: string };

function VideoPreview({ uri, onRemove }: { uri: string; onRemove: () => void }) {
  const filename = uri.split("/").pop() ?? "Selected video";

  return (
    <View style={s.selectedVideo}>
      <Ionicons name="film-outline" size={32} color={COLORS.primary} />
      <View style={{ flex: 1 }}>
        <Text style={s.selectedTitle}>Video selected</Text>
        <Text style={s.selectedName} numberOfLines={1}>{filename}</Text>
      </View>
      <TouchableOpacity style={s.clearBtn} onPress={onRemove}>
        <Ionicons name="close-circle" size={24} color={COLORS.danger} />
      </TouchableOpacity>
    </View>
  );
}

export default function UploadScreen() {
  const [vibe, setVibe] = useState<Vibe | null>(null);
  const [myLeagues, setMyLeagues] = useState<League[]>([]);
  const [videoUri, setVideoUri] = useState<string | null>(null);
  const [caption, setCaption] = useState("");
  const [isPublic, setIsPublic] = useState(true);
  const [selectedLeague, setSelectedLeague] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState(false);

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

      const filename = videoUri.split("/").pop() ?? "video.mp4";
      const ext = filename.split(".").pop() ?? "mp4";
      formData.append("video", {
        uri: videoUri,
        name: filename,
        type: `video/${ext}`,
      } as any);

      await postsApi.create(formData);
      setDone(true);
      setVideoUri(null);
      setCaption("");
    } catch (err: any) {
      Alert.alert("Upload failed", err.response?.data?.detail ?? "Something went wrong");
    } finally {
      setUploading(false);
    }
  };

  if (done) {
    return (
      <View style={s.center}>
        <Ionicons name="checkmark-circle" size={80} color={COLORS.success} />
        <Text style={s.doneTitle}>Post submitted!</Text>
        <Text style={s.doneSub}>Your outfit is in the feed. Good luck! 🤞</Text>
        <TouchableOpacity style={s.btn} onPress={() => setDone(false)}>
          <Text style={s.btnText}>Post another</Text>
        </TouchableOpacity>
      </View>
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
          <Text style={s.noVibeText}>No active vibe right now. Check back later!</Text>
        </View>
      )}

      <View style={s.section}>
        <Text style={s.label}>Video *</Text>
        {videoUri ? (
          <VideoPreview uri={videoUri} onRemove={() => setVideoUri(null)} />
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
          {myLeagues.map((l) => (
            <TouchableOpacity
              key={l.id}
              style={[s.leagueChip, selectedLeague === l.id && s.leagueChipActive]}
              onPress={() => setSelectedLeague(l.id)}
            >
              <Text style={[s.leagueChipText, selectedLeague === l.id && { color: COLORS.primary }]}>{l.name}</Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      <View style={s.section}>
        <View style={s.row}>
          <View>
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
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: "center", alignItems: "center", padding: 24 },
  header: {
    paddingTop: 52, paddingHorizontal: 20, paddingBottom: 14,
    backgroundColor: COLORS.surface, borderBottomWidth: 1, borderBottomColor: COLORS.border,
  },
  title: { color: COLORS.text, fontWeight: "800", fontSize: 22 },
  vibeBanner: {
    margin: 16, borderRadius: 14, padding: 16,
    backgroundColor: "rgba(168,85,247,0.1)",
    borderWidth: 1, borderColor: COLORS.primary, alignItems: "center",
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
    flexDirection: "row", backgroundColor: COLORS.surface,
    borderRadius: 14, overflow: "hidden", borderWidth: 1, borderColor: COLORS.border,
  },
  videoBtn: { flex: 1, alignItems: "center", justifyContent: "center", padding: 32, gap: 8 },
  videoBtnText: { color: COLORS.primary, fontWeight: "600" },
  divider: { width: 1, backgroundColor: COLORS.border },
  selectedVideo: {
    flexDirection: "row", alignItems: "center", gap: 12,
    backgroundColor: COLORS.surface, borderRadius: 14, padding: 16,
    borderWidth: 1, borderColor: COLORS.border,
  },
  selectedTitle: { color: COLORS.text, fontWeight: "700", fontSize: 14 },
  selectedName: { color: COLORS.textMuted, fontSize: 12, marginTop: 3 },
  clearBtn: { padding: 4 },
  input: {
    backgroundColor: COLORS.surface, borderRadius: 12, padding: 14,
    color: COLORS.text, borderWidth: 1, borderColor: COLORS.border,
    height: 90, textAlignVertical: "top",
  },
  charCount: { color: COLORS.textMuted, fontSize: 11, textAlign: "right", marginTop: 4 },
  leagueChip: {
    backgroundColor: COLORS.surface, borderRadius: 20,
    paddingHorizontal: 14, paddingVertical: 8, marginRight: 8,
    borderWidth: 1, borderColor: COLORS.border,
  },
  leagueChipActive: { borderColor: COLORS.primary, backgroundColor: "rgba(168,85,247,0.1)" },
  leagueChipText: { color: COLORS.textMuted, fontWeight: "600" },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  btn: {
    flexDirection: "row", backgroundColor: COLORS.primary,
    margin: 16, marginTop: 24, borderRadius: 14,
    padding: 16, justifyContent: "center", alignItems: "center",
  },
  btnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
  doneTitle: { color: COLORS.text, fontSize: 24, fontWeight: "800", marginTop: 16 },
  doneSub: { color: COLORS.textMuted, fontSize: 14, marginTop: 6, marginBottom: 32 },
});
