import { Stack } from "expo-router";
import { AuthProvider, useAuth } from "../src/context/AuthContext";
import { NotificationsProvider, useNotifications } from "../src/context/NotificationsContext";
import VSMatchAnimation from "../src/components/VSMatchAnimation";
import { SettingsProvider, useSettings } from "../src/context/SettingsContext";
import { ToastProvider } from "../src/context/ToastContext";
import { CelebrationProvider } from "../src/context/CelebrationContext";
import { useEffect } from "react";
import { useRouter, useSegments } from "expo-router";
import { View, ActivityIndicator, Text, TouchableOpacity } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { usePushNotifications } from "../src/hooks/usePushNotifications";
import { authApi } from "../src/services/api";

function RootGuard() {
  const { user, loading, authUnavailable, hasStoredToken, refresh, logout } = useAuth();
  const { colors } = useSettings();
  const segments = useSegments();
  const router = useRouter();

  // Register push notification token when user is logged in
  usePushNotifications(!!user);

  // Advance the daily engagement streak once per app session when authenticated.
  // Idempotent server-side (same UTC day = no-op), so a fire-and-forget call is safe.
  useEffect(() => {
    if (user) {
      authApi.checkIn().catch(() => {});
    }
  }, [user?.id]);

  useEffect(() => {
    if (loading) return;
    const inAuth = segments[0] === "(auth)";
    if (!user && !inAuth && !(authUnavailable && hasStoredToken)) {
      router.replace("/(auth)/login");
    } else if (user && inAuth) {
      router.replace("/(tabs)/feed");
    }
  }, [user, loading, authUnavailable, hasStoredToken]);

  if (loading) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.primary} size="large" />
      </View>
    );
  }

  if (!user && authUnavailable && hasStoredToken) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: colors.bg, padding: 24 }}>
        <Text style={{ color: colors.text, fontSize: 18, fontWeight: "700", textAlign: "center" }}>
          Backend'e ulaşılamıyor
        </Text>
        <Text style={{ color: colors.textMuted, fontSize: 13, textAlign: "center", marginTop: 8 }}>
          Oturumun saklandı. API adresi veya Docker hazır olunca tekrar deneyebilirsin.
        </Text>
        <TouchableOpacity onPress={refresh} style={{ marginTop: 18, backgroundColor: colors.primary, paddingHorizontal: 18, paddingVertical: 10, borderRadius: 10 }}>
          <Text style={{ color: "#fff", fontWeight: "700" }}>Tekrar dene</Text>
        </TouchableOpacity>
        <TouchableOpacity onPress={logout} style={{ marginTop: 12 }}>
          <Text style={{ color: colors.textMuted }}>Çıkış yap</Text>
        </TouchableOpacity>
      </View>
    );
  }

  return (
    <>
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }}>
        <Stack.Screen name="(auth)" />
        <Stack.Screen name="(tabs)" />
      </Stack>
      <GlobalMatchFound />
    </>
  );
}

/** Instant VS screen for the WAITING side: fires wherever the user is in the
 * app when their ranked opponent is found (battle_matched live notification). */
function GlobalMatchFound() {
  const { matchFoundMatchupId, clearMatchFound } = useNotifications();
  const router = useRouter();
  return (
    <VSMatchAnimation
      visible={!!matchFoundMatchupId}
      matchupId={matchFoundMatchupId}
      onClose={() => {
        clearMatchFound();
        router.push("/(tabs)/battles");
      }}
    />
  );
}

export default function RootLayout() {
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SettingsProvider>
        <ToastProvider>
          <CelebrationProvider>
            <AuthProvider>
              <NotificationsProvider>
                <RootGuard />
              </NotificationsProvider>
            </AuthProvider>
          </CelebrationProvider>
        </ToastProvider>
      </SettingsProvider>
    </GestureHandlerRootView>
  );
}
