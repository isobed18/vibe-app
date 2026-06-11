import { Stack } from "expo-router";
import { useSettings } from "../../src/context/SettingsContext";

export default function AuthLayout() {
  const { colors } = useSettings();

  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }} />
  );
}
