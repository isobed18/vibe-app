import React from "react";
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  Switch,
  ScrollView,
} from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { COLORS } from "../src/constants/config";
import { useSettings } from "../src/context/SettingsContext";
import { useAuth } from "../src/context/AuthContext";
import { authApi } from "../src/services/api";

export default function SettingsScreen() {
  const router = useRouter();
  const { user, refresh } = useAuth();
  const [savingGender, setSavingGender] = React.useState(false);

  const changeGender = async (g: "male" | "female") => {
    if (savingGender || user?.gender === g) return;
    setSavingGender(true);
    try {
      await authApi.updateProfile({ gender: g });
      await refresh();
    } catch {}
    setSavingGender(false);
  };

  const {
    language,
    theme,
    isPrivate,
    notificationsEnabled,
    allowBattleRequests,
    setLanguage,
    setTheme,
    setIsPrivate,
    setNotificationsEnabled,
    setAllowBattleRequests,
    t,
  } = useSettings();

  const currentThemeColors = theme === "dark" ? COLORS : {
    ...COLORS,
    bg: "#f3f4f6",
    surface: "#ffffff",
    card: "#f9fafb",
    border: "#e5e7eb",
    text: "#111827",
    textMuted: "#6b7280",
  };

  const localStyles = getStyles(currentThemeColors);

  return (
    <View style={localStyles.container}>
      {/* Header */}
      <View style={localStyles.header}>
        <TouchableOpacity onPress={() => router.back()} hitSlop={12}>
          <Ionicons name="chevron-back" size={26} color={currentThemeColors.text} />
        </TouchableOpacity>
        <Text style={localStyles.headerTitle}>{t("settings")}</Text>
        <View style={{ width: 26 }} />
      </View>

      <ScrollView contentContainerStyle={localStyles.scrollContent}>
        {/* Language Section */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>{t("language")}</Text>
          <View style={localStyles.card}>
            <TouchableOpacity
              style={[
                localStyles.optionRow,
                localStyles.borderBottom,
                language === "TR" && localStyles.activeOption,
              ]}
              onPress={() => setLanguage("TR")}
            >
              <Text style={localStyles.optionText}>Türkçe (TR)</Text>
              {language === "TR" && (
                <Ionicons name="checkmark" size={20} color={COLORS.primary} />
              )}
            </TouchableOpacity>
            <TouchableOpacity
              style={[
                localStyles.optionRow,
                language === "EN" && localStyles.activeOption,
              ]}
              onPress={() => setLanguage("EN")}
            >
              <Text style={localStyles.optionText}>English (EN)</Text>
              {language === "EN" && (
                <Ionicons name="checkmark" size={20} color={COLORS.primary} />
              )}
            </TouchableOpacity>
          </View>
        </View>

        {/* Theme Section */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>{t("theme")}</Text>
          <View style={localStyles.card}>
            <View style={[localStyles.switchRow, localStyles.borderBottom]}>
              <View>
                <Text style={localStyles.optionText}>{t("theme_dark")}</Text>
              </View>
              <Switch
                value={theme === "dark"}
                onValueChange={(val) => setTheme(val ? "dark" : "light")}
                trackColor={{ false: COLORS.border, true: COLORS.primary }}
                thumbColor="#fff"
              />
            </View>
            <View style={localStyles.switchRow}>
              <View>
                <Text style={localStyles.optionText}>{t("theme_light")}</Text>
              </View>
              <Switch
                value={theme === "light"}
                onValueChange={(val) => setTheme(val ? "light" : "dark")}
                trackColor={{ false: COLORS.border, true: COLORS.primary }}
                thumbColor="#fff"
              />
            </View>
          </View>
        </View>

        {/* Privacy Section */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>{t("privacy")}</Text>
          <View style={localStyles.card}>
            <View style={localStyles.switchRow}>
              <View style={{ flex: 1, paddingRight: 16 }}>
                <Text style={localStyles.optionText}>{t("private_account")}</Text>
                <Text style={localStyles.optionDesc}>{t("private_desc")}</Text>
              </View>
              <Switch
                value={isPrivate}
                onValueChange={setIsPrivate}
                trackColor={{ false: COLORS.border, true: COLORS.primary }}
                thumbColor="#fff"
              />
            </View>
          </View>
        </View>

        {/* Notifications Section */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>{t("notifications")}</Text>
          <View style={localStyles.card}>
            <View style={localStyles.switchRow}>
              <View style={{ flex: 1, paddingRight: 16 }}>
                <Text style={localStyles.optionText}>{t("push_notif")}</Text>
                <Text style={localStyles.optionDesc}>{t("push_desc")}</Text>
              </View>
              <Switch
                value={notificationsEnabled}
                onValueChange={setNotificationsEnabled}
                trackColor={{ false: COLORS.border, true: COLORS.primary }}
                thumbColor="#fff"
              />
            </View>
          </View>
        </View>

        {/* Battle Requests Section */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>{t("battle_requests")}</Text>
          <Text style={localStyles.sectionDesc}>{t("battle_req_desc")}</Text>
          <View style={localStyles.card}>
            <TouchableOpacity
              style={[
                localStyles.optionRow,
                localStyles.borderBottom,
                allowBattleRequests === "everyone" && localStyles.activeOption,
              ]}
              onPress={() => setAllowBattleRequests("everyone")}
            >
              <Text style={localStyles.optionText}>{t("everyone")}</Text>
              {allowBattleRequests === "everyone" && (
                <Ionicons name="checkmark" size={20} color={COLORS.primary} />
              )}
            </TouchableOpacity>
            <TouchableOpacity
              style={[
                localStyles.optionRow,
                localStyles.borderBottom,
                allowBattleRequests === "friends" && localStyles.activeOption,
              ]}
              onPress={() => setAllowBattleRequests("friends")}
            >
              <Text style={localStyles.optionText}>{t("friends")}</Text>
              {allowBattleRequests === "friends" && (
                <Ionicons name="checkmark" size={20} color={COLORS.primary} />
              )}
            </TouchableOpacity>
            <TouchableOpacity
              style={[
                localStyles.optionRow,
                allowBattleRequests === "none" && localStyles.activeOption,
              ]}
              onPress={() => setAllowBattleRequests("none")}
            >
              <Text style={localStyles.optionText}>{t("none")}</Text>
              {allowBattleRequests === "none" && (
                <Ionicons name="checkmark" size={20} color={COLORS.primary} />
              )}
            </TouchableOpacity>
          </View>
        </View>

        {/* Gender Section — drives gender-aware recommendations */}
        <View style={localStyles.section}>
          <Text style={localStyles.sectionTitle}>Cinsiyet</Text>
          <Text style={localStyles.sectionDesc}>Öneriler ve kıyafet eşleştirme için kullanılır.</Text>
          <View style={localStyles.card}>
            {([["female", "Kadın"], ["male", "Erkek"]] as const).map(([val, label], i) => (
              <TouchableOpacity
                key={val}
                style={[
                  localStyles.optionRow,
                  i === 0 && localStyles.borderBottom,
                  user?.gender === val && localStyles.activeOption,
                ]}
                onPress={() => changeGender(val)}
                disabled={savingGender}
              >
                <Text style={localStyles.optionText}>{label}</Text>
                {user?.gender === val && (
                  <Ionicons name="checkmark" size={20} color={COLORS.primary} />
                )}
              </TouchableOpacity>
            ))}
          </View>
        </View>
      </ScrollView>
    </View>
  );
}

const getStyles = (colors: any) =>
  StyleSheet.create({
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
      fontSize: 20,
    },
    scrollContent: {
      padding: 16,
      paddingBottom: 40,
    },
    section: {
      marginBottom: 20,
    },
    sectionTitle: {
      color: COLORS.primary,
      fontSize: 13,
      fontWeight: "700",
      textTransform: "uppercase",
      letterSpacing: 1,
      marginBottom: 8,
      paddingLeft: 4,
    },
    sectionDesc: {
      color: colors.textMuted,
      fontSize: 12,
      marginBottom: 8,
      paddingLeft: 4,
    },
    card: {
      backgroundColor: colors.surface,
      borderRadius: 14,
      borderWidth: 1,
      borderColor: colors.border,
      overflow: "hidden",
    },
    optionRow: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      padding: 16,
      backgroundColor: colors.surface,
    },
    switchRow: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      padding: 16,
      backgroundColor: colors.surface,
    },
    borderBottom: {
      borderBottomWidth: 1,
      borderBottomColor: colors.border,
    },
    activeOption: {
      backgroundColor: "rgba(168,85,247,0.05)",
    },
    optionText: {
      color: colors.text,
      fontSize: 15,
      fontWeight: "600",
    },
    optionDesc: {
      color: colors.textMuted,
      fontSize: 12,
      marginTop: 4,
      lineHeight: 16,
    },
  });
