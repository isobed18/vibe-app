import { Stack } from "expo-router";
import { AuthProvider, useAuth } from "../src/context/AuthContext";
import { NotificationsProvider } from "../src/context/NotificationsContext";
import { useEffect } from "react";
import { useRouter, useSegments } from "expo-router";
import { View, ActivityIndicator, Text, TouchableOpacity } from "react-native";
import { COLORS } from "../src/constants/config";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { usePushNotifications } from "../src/hooks/usePushNotifications";
import { authApi } from "../src/services/api";

function RootGuard() {
  const { user, loading, authUnavailable, hasStoredToken, refresh, logout } = useAuth();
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
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: COLORS.bg }}>
        <ActivityIndicator color={COLORS.primary} size="large" />
      </View>
    );
  }

  if (!user && authUnavailable && hasStoredToken) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: COLORS.bg, padding: 24 }}>
        <Text style={{ color: COLORS.text, fontSize: 18, fontWeight: "700", textAlign: "center" }}>
          Backend'e ulaşılamıyor
        </Text>
        <Text style={{ color: COLORS.textMuted, fontSize: 13, textAlign: "center", marginTop: 8 }}>
          Oturumun saklandı. API adresi veya Docker hazır olunca tekrar deneyebilirsin.
        </Text>
        <TouchableOpacity onPress={refresh} style={{ marginTop: 18, backgroundColor: COLORS.primary, paddingHorizontal: 18, paddingVertical: 10, borderRadius: 10 }}>
          <Text style={{ color: "#fff", fontWeight: "700" }}>Tekrar dene</Text>
        </TouchableOpacity>
        <TouchableOpacity onPress={logout} style={{ marginTop: 12 }}>
          <Text style={{ color: COLORS.textMuted }}>Çıkış yap</Text>
        </TouchableOpacity>
      </View>
    );
  }

  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: COLORS.bg } }}>
      <Stack.Screen name="(auth)" />
      <Stack.Screen name="(tabs)" />
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <AuthProvider>
        <NotificationsProvider>
          <RootGuard />
        </NotificationsProvider>
      </AuthProvider>
    </GestureHandlerRootView>
  );
}
