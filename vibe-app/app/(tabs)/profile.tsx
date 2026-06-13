import React, { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  FlatList,
  Image,
  Modal,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import * as ImagePicker from "expo-image-picker";
import { useFocusEffect, useRouter } from "expo-router";
import { WeekStreakBar } from "../../src/components/WeekStreakBar";
import { RankAvatar, rankLabel } from "../../src/components/RankAvatar";
import { colorWithAlpha } from "../../src/constants/config";
import { useAuth } from "../../src/context/AuthContext";
import { useSettings } from "../../src/context/SettingsContext";
import { authApi, postsApi } from "../../src/services/api";
import { xp_to_next_level_client } from "../../src/utils/xpUtils";

type Post = {
  id: string;
  vibe_prompt: string | null;
  vibe_emoji: string | null;
  avg_rating: number;
  rating_count: number;
  visibility: string;
  created_at: string;
};

const RANK_COLOR: Record<string, string> = {
  iron: "#9ca3af",
  bronze: "#b45309",
  silver: "#9ca3af",
  gold: "#f59e0b",
  platinum: "#a78bfa",
  diamond: "#38bdf8",
  master: "#ec4899",
  grandmaster: "#f97316",
};

function StatBadge({ label, value, color }: { label: string; value: string | number; color?: string }) {
  const { colors } = useSettings();
  const s = styles(colors);
  return (
    <View style={s.statBox}>
      <Text style={[s.statValue, color ? { color } : null]}>{value}</Text>
      <Text style={s.statLabel}>{label}</Text>
    </View>
  );
}

function RatingBar({ value }: { value: number }) {
  const { colors } = useSettings();
  const stars = Math.round(value);
  return (
    <View style={{ flexDirection: "row" }}>
      {[1, 2, 3, 4, 5].map((star) => (
        <Ionicons
          key={star}
          name={star <= stars ? "star" : "star-outline"}
          size={14}
          color={star <= stars ? colors.star : colors.textMuted}
        />
      ))}
    </View>
  );
}

function PostCard({ post }: { post: Post }) {
  const router = useRouter();
  const { colors } = useSettings();
  const s = styles(colors);
  const date = new Date(post.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const vibeLabel = post.vibe_prompt ? `${post.vibe_emoji ?? "✨"} ${post.vibe_prompt}` : "Freestyle post";
  return (
    <TouchableOpacity style={s.postCard} onPress={() => router.push(`/post/${post.id}`)}>
      <View style={s.vibeBadge}>
        <Text style={s.vibeText}>{vibeLabel}</Text>
      </View>
      <Text style={s.postDate}>{date}</Text>
      <View style={s.ratingRow}>
        <RatingBar value={post.avg_rating} />
        <Text style={s.ratingText}>{post.avg_rating.toFixed(1)} · {post.rating_count} ratings</Text>
      </View>
      <Text style={s.postVisibility}>{post.visibility === "public" ? "Public" : "League only"}</Text>
    </TouchableOpacity>
  );
}

export default function ProfileScreen() {
  const { user, logout, refresh: refreshUser } = useAuth();
  const { colors } = useSettings();
  const router = useRouter();
  const s = styles(colors);
  const [posts, setPosts] = useState<Post[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [bioDraft, setBioDraft] = useState("");
  const [avatarDraft, setAvatarDraft] = useState("");
  const [genderDraft, setGenderDraft] = useState<"male" | "female" | "">("");
  const [socialDraft, setSocialDraft] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const load = async () => {
    try {
      const { data } = await postsApi.mine();
      setPosts(data);
    } catch {
      setPosts([]);
    }
    setLoading(false);
  };

  useFocusEffect(useCallback(() => { load(); refreshUser(); }, []));

  const refresh = async () => {
    setRefreshing(true);
    await Promise.all([load(), refreshUser()]);
    setRefreshing(false);
  };

  const openEdit = () => {
    setBioDraft(user?.bio ?? "");
    setAvatarDraft(user?.avatar_url ?? "");
    setGenderDraft((user?.gender as any) ?? "");
    setSocialDraft("");
    setEditOpen(true);
  };

  const pickAvatar = async () => {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return;
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: "images",
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.85,
    });
    if (!result.canceled && result.assets[0]?.uri) setAvatarDraft(result.assets[0].uri);
  };

  const saveProfile = async () => {
    try {
      setSavingProfile(true);
      await authApi.updateProfile({
        bio: bioDraft.trim(),
        avatar_url: avatarDraft.trim() || undefined,
        gender: genderDraft || undefined,
      });
      await refreshUser();
      setEditOpen(false);
    } catch {
      Alert.alert("Profile update failed", "Please try again.");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleLogout = () => {
    Alert.alert("Log out", "Are you sure?", [
      { text: "Cancel", style: "cancel" },
      { text: "Log out", style: "destructive", onPress: logout },
    ]);
  };

  const totalRatings = posts.reduce((sum, post) => sum + post.rating_count, 0);
  const ratingScoreSum = posts.reduce((sum, post) => sum + (post.avg_rating * post.rating_count), 0);
  const avgRating = totalRatings > 0 ? ratingScoreSum / totalRatings : 0;
  const xp = user ? xp_to_next_level_client(user.xp) : null;
  const tier = user?.rank_tier ?? "iron";

  return (
    <View style={s.container}>
      <View style={s.header}>
        <Text style={s.title}>Profile</Text>
        <View style={s.headerActions}>
          <TouchableOpacity onPress={() => router.push("/notifications")} hitSlop={8}>
            <Ionicons name="notifications-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/settings")} hitSlop={8}>
            <Ionicons name="settings-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
          <TouchableOpacity onPress={() => router.push("/achievements")} hitSlop={8}>
            <Ionicons name="ribbon-outline" size={22} color={colors.star} />
          </TouchableOpacity>
          <TouchableOpacity onPress={handleLogout} hitSlop={8}>
            <Ionicons name="log-out-outline" size={22} color={colors.textMuted} />
          </TouchableOpacity>
        </View>
      </View>

      <FlatList
        data={posts}
        keyExtractor={(post) => post.id}
        renderItem={({ item }) => <PostCard post={item} />}
        contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 40 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.primary} />}
        ListHeaderComponent={
          <>
            <View style={s.profileRow}>
              <TouchableOpacity onPress={openEdit} activeOpacity={0.85}>
                <RankAvatar tier={tier} avatarUrl={user?.avatar_url} username={user?.username} size={112} animated={false} />
              </TouchableOpacity>
              <View style={{ flex: 1 }}>
                <Text style={s.username}>@{user?.username}</Text>
                {user?.bio ? <Text style={s.bio}>{user.bio}</Text> : <Text style={s.bioMuted}>Add a bio from edit profile.</Text>}
                <TouchableOpacity style={s.editButton} onPress={openEdit}>
                  <Ionicons name="create-outline" size={14} color={colors.primary} />
                  <Text style={s.editText}>Edit profile</Text>
                </TouchableOpacity>
                <View style={[s.rankBadge, { borderColor: RANK_COLOR[tier] ?? colors.primary }]}>
                  <Text style={[s.rankText, { color: RANK_COLOR[tier] ?? colors.primary }]}>
                    {rankLabel(tier)} · {user?.rank_points ?? 0} RP
                  </Text>
                </View>
              </View>
            </View>

            {xp && (
              <View style={s.xpBox}>
                <View style={s.xpHeader}>
                  <Text style={s.xpLabel}>{user?.xp ?? 0} XP</Text>
                  <Text style={s.xpNext}>{xp.nextLevel ? `Lv ${xp.nextLevel} in ${xp.xpNeeded} XP` : "Max level"}</Text>
                </View>
                <View style={s.xpBar}>
                  <View style={[s.xpFill, { width: `${xp.progressPct}%` as any }]} />
                </View>
              </View>
            )}

            <WeekStreakBar />

            <View style={s.socialRow}>
              <TouchableOpacity style={s.socialStat} onPress={() => router.push("/friends?tab=followers")}>
                <Text style={s.socialNum}>{user?.followers_count ?? 0}</Text>
                <Text style={s.socialLabel}>Followers</Text>
              </TouchableOpacity>
              <View style={s.socialDivider} />
              <TouchableOpacity style={s.socialStat} onPress={() => router.push("/friends?tab=following")}>
                <Text style={s.socialNum}>{user?.following_count ?? 0}</Text>
                <Text style={s.socialLabel}>Following</Text>
              </TouchableOpacity>
              <View style={s.socialDivider} />
              <TouchableOpacity style={s.socialStat} onPress={() => router.push("/leaderboard")}>
                <Text style={s.socialNum}>{rankLabel(tier)}</Text>
                <Text style={s.socialLabel}>Rank</Text>
              </TouchableOpacity>
            </View>

            <View style={s.statsRow}>
              <StatBadge label="Posts" value={posts.length} />
              <StatBadge label="Avg rating" value={avgRating.toFixed(1)} color={colors.star} />
              <StatBadge label="Ratings" value={totalRatings} />
            </View>
            <View style={s.statsRow}>
              <StatBadge label="Battle wins" value={user?.battle_wins ?? 0} color={colors.primary} />
              <StatBadge label="Battle streak" value={user?.battle_streak ?? 0} />
              <StatBadge label="Post streak" value={user?.post_streak ?? 0} color="#f97316" />
            </View>

            <Text style={s.sectionTitle}>Post history</Text>
            {loading && <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />}
          </>
        }
        ListEmptyComponent={!loading ? <Text style={s.empty}>No posts yet. Share your first outfit.</Text> : null}
      />

      <Modal visible={editOpen} transparent animationType="slide" onRequestClose={() => setEditOpen(false)}>
        <View style={s.modalShade}>
          <View style={s.modalCard}>
            <View style={s.modalHeader}>
              <Text style={s.modalTitle}>Edit profile</Text>
              <TouchableOpacity onPress={() => setEditOpen(false)} hitSlop={8}>
                <Ionicons name="close" size={24} color={colors.text} />
              </TouchableOpacity>
            </View>
            <ScrollView showsVerticalScrollIndicator={false}>
              <TouchableOpacity style={s.avatarEdit} onPress={pickAvatar}>
                {avatarDraft ? (
                  <Image source={{ uri: avatarDraft }} style={s.avatarPreview} />
                ) : (
                  <RankAvatar tier={tier} username={user?.username} size={92} animated={false} />
                )}
                <Text style={s.avatarEditText}>Change profile photo</Text>
              </TouchableOpacity>

              <Text style={s.inputLabel}>Bio</Text>
              <TextInput
                style={[s.input, s.bioInput]}
                value={bioDraft}
                onChangeText={setBioDraft}
                placeholder="Short bio"
                placeholderTextColor={colors.textMuted}
                multiline
                maxLength={180}
              />

              <Text style={s.inputLabel}>Gender</Text>
              <View style={s.segmentRow}>
                {[
                  ["male", "Male"],
                  ["female", "Female"],
                  ["", "Unset"],
                ].map(([value, label]) => (
                  <TouchableOpacity
                    key={value}
                    style={[s.segment, genderDraft === value && s.segmentActive]}
                    onPress={() => setGenderDraft(value as any)}
                  >
                    <Text style={[s.segmentText, genderDraft === value && s.segmentTextActive]}>{label}</Text>
                  </TouchableOpacity>
                ))}
              </View>

              <Text style={s.inputLabel}>Social links</Text>
              <TextInput
                style={s.input}
                value={socialDraft}
                onChangeText={setSocialDraft}
                placeholder="Instagram, TikTok, website"
                placeholderTextColor={colors.textMuted}
              />
              <Text style={s.helpText}>Display-only for now; account-link storage can be wired later.</Text>

              <TouchableOpacity style={[s.saveBtn, savingProfile && { opacity: 0.6 }]} onPress={saveProfile} disabled={savingProfile}>
                {savingProfile ? <ActivityIndicator color="#fff" /> : <Text style={s.saveBtnText}>Save profile</Text>}
              </TouchableOpacity>
            </ScrollView>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = (colors: any) => StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingTop: 52,
    paddingHorizontal: 20,
    paddingBottom: 14,
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  title: { color: colors.text, fontWeight: "900", fontSize: 22 },
  headerActions: { flexDirection: "row", alignItems: "center", gap: 16 },
  profileRow: { flexDirection: "row", alignItems: "center", gap: 16, paddingVertical: 18 },
  username: { color: colors.text, fontWeight: "900", fontSize: 20 },
  bio: { color: colors.textMuted, fontSize: 13, marginTop: 4 },
  bioMuted: { color: colors.textMuted, fontSize: 13, marginTop: 4, fontStyle: "italic" },
  editButton: { flexDirection: "row", alignItems: "center", gap: 5, alignSelf: "flex-start", marginTop: 8 },
  editText: { color: colors.primary, fontWeight: "800", fontSize: 12 },
  rankBadge: { borderWidth: 1, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 4, alignSelf: "flex-start", marginTop: 8 },
  rankText: { fontWeight: "900", fontSize: 12 },
  xpBox: { marginBottom: 14 },
  xpHeader: { flexDirection: "row", justifyContent: "space-between", marginBottom: 6 },
  xpLabel: { color: colors.text, fontWeight: "800", fontSize: 13 },
  xpNext: { color: colors.textMuted, fontSize: 12 },
  xpBar: { height: 8, backgroundColor: colors.border, borderRadius: 4, overflow: "hidden" },
  xpFill: { height: "100%", backgroundColor: colors.primary, borderRadius: 4 },
  socialRow: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 14,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: colors.border,
  },
  socialStat: { flex: 1, alignItems: "center" },
  socialNum: { color: colors.text, fontWeight: "900", fontSize: 18 },
  socialLabel: { color: colors.textMuted, fontSize: 11, marginTop: 2 },
  socialDivider: { width: 1, height: 32, backgroundColor: colors.border },
  statsRow: { flexDirection: "row", marginBottom: 10, gap: 8 },
  statBox: { flex: 1, backgroundColor: colors.card, borderRadius: 14, padding: 14, alignItems: "center", borderWidth: 1, borderColor: colors.border },
  statValue: { color: colors.text, fontWeight: "900", fontSize: 20 },
  statLabel: { color: colors.textMuted, fontSize: 11, fontWeight: "700", marginTop: 2 },
  sectionTitle: { color: colors.text, fontWeight: "900", fontSize: 16, marginTop: 8, marginBottom: 14 },
  postCard: { backgroundColor: colors.card, borderRadius: 14, padding: 14, marginBottom: 10, borderWidth: 1, borderColor: colors.border },
  vibeBadge: { backgroundColor: colorWithAlpha(colors.primary, 0.1), borderRadius: 8, paddingHorizontal: 8, paddingVertical: 4, alignSelf: "flex-start", marginBottom: 8 },
  vibeText: { color: colors.primary, fontWeight: "800", fontSize: 12 },
  postDate: { color: colors.textMuted, fontSize: 11 },
  ratingRow: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 5 },
  ratingText: { color: colors.textMuted, fontSize: 12 },
  postVisibility: { color: colors.textMuted, fontSize: 11, marginTop: 5 },
  empty: { color: colors.textMuted, textAlign: "center", marginTop: 40 },
  modalShade: { flex: 1, backgroundColor: "rgba(0,0,0,0.55)", justifyContent: "flex-end" },
  modalCard: {
    maxHeight: "88%",
    backgroundColor: colors.bg,
    borderTopLeftRadius: 22,
    borderTopRightRadius: 22,
    padding: 18,
    borderWidth: 1,
    borderColor: colors.border,
  },
  modalHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 12 },
  modalTitle: { color: colors.text, fontSize: 20, fontWeight: "900" },
  avatarEdit: { alignItems: "center", marginBottom: 18 },
  avatarPreview: { width: 92, height: 92, borderRadius: 46, marginBottom: 8 },
  avatarEditText: { color: colors.primary, fontWeight: "900", marginTop: 8 },
  inputLabel: { color: colors.text, fontWeight: "900", fontSize: 13, marginTop: 12, marginBottom: 8 },
  input: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, color: colors.text, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 11 },
  bioInput: { minHeight: 88, textAlignVertical: "top" },
  segmentRow: { flexDirection: "row", gap: 8 },
  segment: { flex: 1, borderRadius: 999, borderWidth: 1, borderColor: colors.border, paddingVertical: 10, alignItems: "center", backgroundColor: colors.surface },
  segmentActive: { borderColor: colors.primary, backgroundColor: colorWithAlpha(colors.primary, 0.12) },
  segmentText: { color: colors.textMuted, fontWeight: "900" },
  segmentTextActive: { color: colors.primary },
  helpText: { color: colors.textMuted, fontSize: 11, marginTop: 6 },
  saveBtn: { backgroundColor: colors.primary, borderRadius: 12, alignItems: "center", paddingVertical: 14, marginTop: 20 },
  saveBtnText: { color: "#fff", fontWeight: "900" },
});
