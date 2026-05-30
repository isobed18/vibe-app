import { Redirect } from "expo-router";
import { useAuth } from "../src/context/AuthContext";
import { View, ActivityIndicator, Text } from "react-native";
import { COLORS } from "../src/constants/config";
import { useSettings } from "../src/context/SettingsContext";

export default function Index() {
  const { user, loading, authUnavailable, hasStoredToken } = useAuth();
  const { colors } = useSettings();

  if (loading) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.primary} size="large" />
      </View>
    );
  }

  if (authUnavailable && hasStoredToken) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: colors.bg, padding: 24 }}>
        <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700", textAlign: "center" }}>
          Backend'e ulaşılamıyor
        </Text>
      </View>
    );
  }

  return <Redirect href={user ? "/(tabs)/feed" : "/(auth)/login"} />;
}
