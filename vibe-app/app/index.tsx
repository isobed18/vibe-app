import { Redirect } from "expo-router";
import { useAuth } from "../src/context/AuthContext";
import { View, ActivityIndicator, Text } from "react-native";
import { COLORS } from "../src/constants/config";

export default function Index() {
  const { user, loading, authUnavailable, hasStoredToken } = useAuth();

  if (loading) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: COLORS.bg }}>
        <ActivityIndicator color={COLORS.primary} size="large" />
      </View>
    );
  }

  if (authUnavailable && hasStoredToken) {
    return (
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", backgroundColor: COLORS.bg, padding: 24 }}>
        <Text style={{ color: COLORS.text, fontSize: 16, fontWeight: "700", textAlign: "center" }}>
          Backend'e ulaşılamıyor
        </Text>
      </View>
    );
  }

  return <Redirect href={user ? "/(tabs)/feed" : "/(auth)/login"} />;
}
