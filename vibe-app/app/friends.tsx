import React, { useCallback, useEffect, useState } from "react";
import {
  View,
  Text,
  FlatList,
  StyleSheet,
  TouchableOpacity,
  ActivityIndicator,
  RefreshControl,
  Modal,
  TextInput,
  Alert,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { followsApi, battlesApi, vibesApi } from "../src/services/api";
import { useAuth } from "../src/context/AuthContext";
import { useSettings } from "../src/context/SettingsContext";
import { useToast } from "../src/context/ToastContext";
import * as Haptics from "expo-haptics";

type Friend = {
  id: string;
  username: string;
  avatar_url: string | null;
  level: number;
  rank_tier: string | null;
  is_following?: boolean;
};

type FriendsTab = "followers" | "following" | "search";

export default function FriendsScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const { colors, t } = useSettings();
  const { showToast } = useToast();
  const s = getStyles(colors);
  const params = useLocalSearchParams();
  const initialTab = (params.tab as FriendsTab) || "followers";

  const [activeTab, setActiveTab] = useState<FriendsTab>(initialTab);
  const [items, setItems] = useState<Friend[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Challenge Modal State
  const [selectedFriend, setSelectedFriend] = useState<Friend | null>(null);
  const [customPrompt, setCustomPrompt] = useState("");
  const [sendingChallenge, setSendingChallenge] = useState(false);

  const loadFriends = useCallback(async () => {
    if (!user) return;
    try {
      if (activeTab === "search") {
        if (!searchQuery.trim()) {
          setItems([]);
          return;
        }
        const { data } = await followsApi.search(searchQuery.trim());
        setItems(data);
        return;
      }
      if (activeTab === "followers") {
        const { data } = await followsApi.followers(user.id);
        setItems(data);
      } else {
        const { data } = await followsApi.following(user.id);
        setItems(data);
      }
    } catch (err) {
      console.error("Failed to load friends", err);
    } finally {
      setLoading(false);
    }
  }, [user, activeTab, searchQuery]);

  useEffect(() => {
    setLoading(true);
    loadFriends();
  }, [loadFriends]);

  const onRefresh = async () => {
    setRefreshing(true);
    await loadFriends();
    setRefreshing(false);
  };

  const handleUnfollow = async (targetId: string) => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    try {
      await followsApi.unfollow(targetId);
      setItems((prev) => prev.filter((f) => f.id !== targetId));
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
    } catch (err) {
      showToast({ title: "Error", message: "Failed to unfollow", variant: "error" });
    }
  };

  const handleToggleFollow = async (target: Friend) => {
    if (target.id === user?.id) return;
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    try {
      if (target.is_following) {
        await followsApi.unfollow(target.id);
        setItems((prev) => prev.map((f) => (f.id === target.id ? { ...f, is_following: false } : f)));
      } else {
        await followsApi.follow(target.id);
        setItems((prev) => prev.map((f) => (f.id === target.id ? { ...f, is_following: true } : f)));
      }
    } catch {
      showToast({ title: "Error", message: "Follow action failed", variant: "error" });
    }
  };

  const handleChallenge = async () => {
    if (!selectedFriend || !customPrompt.trim()) return;

    try {
      setSendingChallenge(true);
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);

      // 1. Create a custom Vibe on the content-service
      const now = new Date();
      const end = new Date();
      end.setDate(now.getDate() + 7); // active for 7 days

      const { data: vibe } = await vibesApi.create({
        week_number: 9999,
        prompt_text: customPrompt.trim(),
        emoji: "⚔️",
        description: "Özel Düello / Custom Battle",
        start_at: now.toISOString(),
        end_at: end.toISOString(),
        kind: "custom", // never touches the weekly ranked vibe
      });

      // 2. Create the matchup in league-service
      await battlesApi.challenge(selectedFriend.id, vibe.id);

      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      Alert.alert(
        t("custom_battle_title"),
        t("send_request") + "!",
        [
          {
            text: "Tamam",
            onPress: () => {
              setSelectedFriend(null);
              setCustomPrompt("");
            },
          },
        ]
      );
    } catch (err: any) {
      console.error(err);
      Alert.alert("Error", "Meydan okuma gönderilemedi");
    } finally {
      setSendingChallenge(false);
    }
  };

  return (
    <View style={s.container}>
      {/* Header */}
      <View style={s.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
          <Ionicons name="chevron-back" size={26} color={colors.text} />
        </TouchableOpacity>
        <Text style={s.headerTitle}>@{user?.username} Arkadaşlar</Text>
        <View style={{ width: 26 }} />
      </View>

      {/* Tabs */}
      <View style={s.tabBar}>
        <TouchableOpacity
          style={[s.tab, activeTab === "followers" && s.tabActive]}
          onPress={() => setActiveTab("followers")}
        >
          <Text style={[s.tabText, activeTab === "followers" && s.tabTextActive]}>
            {t("followers")}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[s.tab, activeTab === "following" && s.tabActive]}
          onPress={() => setActiveTab("following")}
        >
          <Text style={[s.tabText, activeTab === "following" && s.tabTextActive]}>
            {t("following")}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[s.tab, activeTab === "search" && s.tabActive]}
          onPress={() => setActiveTab("search")}
        >
          <Text style={[s.tabText, activeTab === "search" && s.tabTextActive]}>
            Search
          </Text>
        </TouchableOpacity>
      </View>

      {activeTab === "search" && (
        <View style={s.searchBox}>
          <Ionicons name="search" size={18} color={colors.textMuted} />
          <TextInput
            value={searchQuery}
            onChangeText={setSearchQuery}
            placeholder="Search people by username"
            placeholderTextColor={colors.textMuted}
            autoCapitalize="none"
            style={s.searchInput}
          />
        </View>
      )}

      {loading ? (
        <ActivityIndicator color={colors.primary} style={{ marginTop: 60 }} />
      ) : (
        <FlatList
          data={items}
          keyExtractor={(item) => item.id}
          contentContainerStyle={{ padding: 16 }}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.primary} />
          }
          ListEmptyComponent={
            <View style={s.empty}>
              <Ionicons name="people-outline" size={48} color={colors.textMuted} />
              <Text style={s.emptyText}>Henüz liste boş.</Text>
            </View>
          }
          renderItem={({ item }) => (
            <View style={s.row}>
              <View style={s.avatar}>
                <Text style={s.avatarText}>{item.username[0]?.toUpperCase()}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={s.username}>@{item.username}</Text>
                <Text style={s.userInfo}>
                  Lv {item.level} · {item.rank_tier ? item.rank_tier.toUpperCase() : "IRON"}
                </Text>
              </View>

              {/* Challenge Button in Following Tab */}
              {activeTab === "following" && (
                <TouchableOpacity
                  style={s.challengeBtn}
                  onPress={() => {
                    setSelectedFriend(item);
                  }}
                >
                  <Text style={s.challengeBtnText}>{t("challenge")}</Text>
                </TouchableOpacity>
              )}

              {/* Unfollow button */}
              {activeTab === "following" && (
                <TouchableOpacity
                  style={s.unfollowBtn}
                  onPress={() => handleUnfollow(item.id)}
                >
                  <Ionicons name="person-remove-outline" size={18} color={colors.textMuted} />
                </TouchableOpacity>
              )}
              {activeTab === "search" && item.id !== user?.id && (
                <TouchableOpacity
                  style={[s.followBtn, item.is_following && s.followBtnDone]}
                  onPress={() => handleToggleFollow(item)}
                >
                  <Ionicons
                    name={item.is_following ? "checkmark" : "person-add-outline"}
                    size={16}
                    color="#fff"
                  />
                  <Text style={s.followBtnText}>{item.is_following ? "Following" : "Follow"}</Text>
                </TouchableOpacity>
              )}
            </View>
          )}
        />
      )}

      {/* Challenge Vibe Prompt Modal */}
      <Modal
        visible={selectedFriend !== null}
        transparent
        animationType="slide"
        onRequestClose={() => setSelectedFriend(null)}
      >
        <View style={s.modalOverlay}>
          <View style={s.modalContent}>
            <View style={s.modalHeader}>
              <Text style={s.modalTitle}>{t("custom_battle_title")}</Text>
              <TouchableOpacity onPress={() => setSelectedFriend(null)} hitSlop={8}>
                <Ionicons name="close" size={24} color={colors.text} />
              </TouchableOpacity>
            </View>

            <Text style={s.modalSub}>
              @{selectedFriend?.username} kullanıcısına meydan oku!
            </Text>

            <TextInput
              style={s.input}
              placeholder={t("enter_custom_prompt")}
              placeholderTextColor={colors.textMuted}
              value={customPrompt}
              onChangeText={setCustomPrompt}
              maxLength={100}
            />

            <TouchableOpacity
              style={[s.sendBtn, !customPrompt.trim() && { opacity: 0.5 }]}
              onPress={handleChallenge}
              disabled={!customPrompt.trim() || sendingChallenge}
            >
              {sendingChallenge ? (
                <ActivityIndicator color="#fff" />
              ) : (
                <Text style={s.sendBtnText}>{t("send_request")}</Text>
              )}
            </TouchableOpacity>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const getStyles = (colors: any) => StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingTop: 52,
    paddingHorizontal: 16,
    paddingBottom: 14,
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  headerTitle: {
    color: colors.text,
    fontWeight: "800",
    fontSize: 18,
  },
  tabBar: {
    flexDirection: "row",
    backgroundColor: colors.surface,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  tab: {
    flex: 1,
    paddingVertical: 14,
    alignItems: "center",
  },
  tabActive: {
    borderBottomWidth: 2,
    borderBottomColor: colors.primary,
  },
  tabText: {
    color: colors.textMuted,
    fontWeight: "600",
    fontSize: 14,
  },
  tabTextActive: {
    color: colors.primary,
  },
  searchBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    margin: 16,
    marginBottom: 4,
    paddingHorizontal: 12,
    paddingVertical: 10,
    borderRadius: 14,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  searchInput: {
    flex: 1,
    color: colors.text,
    fontWeight: "600",
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 12,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: colors.border,
  },
  avatar: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
    marginRight: 12,
  },
  avatarText: {
    color: "#fff",
    fontWeight: "700",
    fontSize: 16,
  },
  username: {
    color: colors.text,
    fontWeight: "700",
    fontSize: 14,
  },
  userInfo: {
    color: colors.textMuted,
    fontSize: 12,
    marginTop: 2,
  },
  challengeBtn: {
    backgroundColor: colors.primary,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 18,
    marginRight: 8,
  },
  challengeBtnText: {
    color: "#fff",
    fontSize: 12,
    fontWeight: "700",
  },
  unfollowBtn: {
    padding: 8,
    borderRadius: 18,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  followBtn: {
    minWidth: 98,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    backgroundColor: colors.primary,
    paddingHorizontal: 12,
    paddingVertical: 9,
    borderRadius: 18,
  },
  followBtnDone: {
    backgroundColor: colors.success,
  },
  followBtnText: {
    color: "#fff",
    fontWeight: "800",
    fontSize: 12,
  },
  empty: {
    alignItems: "center",
    justifyContent: "center",
    marginTop: 100,
    gap: 12,
  },
  emptyText: {
    color: colors.textMuted,
    fontSize: 14,
  },
  // Modal Styles
  modalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.6)",
    justifyContent: "center",
    padding: 24,
  },
  modalContent: {
    backgroundColor: colors.surface,
    borderRadius: 20,
    padding: 20,
    borderWidth: 1,
    borderColor: colors.border,
  },
  modalHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: 12,
  },
  modalTitle: {
    color: colors.text,
    fontSize: 18,
    fontWeight: "800",
  },
  modalSub: {
    color: colors.textMuted,
    fontSize: 14,
    marginBottom: 16,
  },
  input: {
    backgroundColor: colors.card,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    color: colors.text,
    fontSize: 15,
    padding: 14,
    marginBottom: 20,
  },
  sendBtn: {
    backgroundColor: colors.primary,
    borderRadius: 25,
    paddingVertical: 14,
    alignItems: "center",
    shadowColor: colors.primary,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.3,
    shadowRadius: 6,
    elevation: 4,
  },
  sendBtnText: {
    color: "#fff",
    fontSize: 15,
    fontWeight: "800",
  },
});
