import React, { useState } from "react";
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet,
  KeyboardAvoidingView, Platform, Alert, ActivityIndicator, ScrollView,
} from "react-native";
import { Link } from "expo-router";
import { useAuth } from "../../src/context/AuthContext";
import { COLORS } from "../../src/constants/config";
import { useSettings } from "../../src/context/SettingsContext";

export default function RegisterScreen() {
  const { register } = useAuth();
  const { colors } = useSettings();
  const s = getStyles(colors);

  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [gender, setGender] = useState<"male" | "female" | null>(null);
  const [loading, setLoading] = useState(false);

  const handleRegister = async () => {
    if (!username || !email || !password) return Alert.alert("Fill in all fields");
    if (!gender) return Alert.alert("Cinsiyet seç", "Sana uygun öneriler için cinsiyetini seç.");
    try {
      setLoading(true);
      await register(username.trim(), email.trim().toLowerCase(), password, gender);
    } catch (err: any) {
      Alert.alert("Registration failed", err.response?.data?.detail ?? "Something went wrong");
    } finally {
      setLoading(false);
    }
  };

  return (
    <KeyboardAvoidingView style={s.container} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView contentContainerStyle={s.inner} keyboardShouldPersistTaps="handled">
        <Text style={s.logo}>vibe ✨</Text>
        <Text style={s.tagline}>Join the competition</Text>

        <TextInput
          style={s.input}
          placeholder="Username"
          placeholderTextColor={colors.textMuted}
          autoCapitalize="none"
          value={username}
          onChangeText={setUsername}
        />
        <TextInput
          style={s.input}
          placeholder="Email"
          placeholderTextColor={colors.textMuted}
          autoCapitalize="none"
          keyboardType="email-address"
          value={email}
          onChangeText={setEmail}
        />
        <TextInput
          style={s.input}
          placeholder="Password (min 6 chars)"
          placeholderTextColor={colors.textMuted}
          secureTextEntry
          value={password}
          onChangeText={setPassword}
        />

        <Text style={s.genderLabel}>Cinsiyet</Text>
        <View style={s.genderRow}>
          {([["female", "Kadın", "♀"], ["male", "Erkek", "♂"]] as const).map(([val, label, sym]) => (
            <TouchableOpacity
              key={val}
              style={[s.genderBtn, gender === val && s.genderBtnActive]}
              onPress={() => setGender(val)}
            >
              <Text style={[s.genderText, gender === val && s.genderTextActive]}>{sym} {label}</Text>
            </TouchableOpacity>
          ))}
        </View>

        <TouchableOpacity style={s.btn} onPress={handleRegister} disabled={loading}>
          {loading ? <ActivityIndicator color="#fff" /> : <Text style={s.btnText}>Create account</Text>}
        </TouchableOpacity>

        <Link href="/(auth)/login" asChild>
          <TouchableOpacity style={s.link}>
            <Text style={s.linkText}>Already have an account? <Text style={{ color: colors.primary }}>Log in</Text></Text>
          </TouchableOpacity>
        </Link>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const getStyles = (colors: any) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    inner: { flexGrow: 1, justifyContent: "center", paddingHorizontal: 28, paddingVertical: 40 },
    logo: { fontSize: 42, fontWeight: "800", color: colors.primary, textAlign: "center", marginBottom: 4 },
    tagline: { color: colors.textMuted, textAlign: "center", marginBottom: 40, fontSize: 14 },
    input: {
      backgroundColor: colors.surface,
      borderRadius: 12,
      padding: 16,
      color: colors.text,
      marginBottom: 14,
      fontSize: 15,
      borderWidth: 1,
      borderColor: colors.border,
    },
    btn: {
      backgroundColor: colors.primary,
      borderRadius: 12,
      padding: 16,
      alignItems: "center",
      marginTop: 4,
    },
    btnText: { color: "#fff", fontWeight: "700", fontSize: 16 },
    genderLabel: { color: colors.textMuted, fontSize: 13, marginBottom: 8, marginLeft: 2 },
    genderRow: { flexDirection: "row", gap: 12, marginBottom: 14 },
    genderBtn: {
      flex: 1, backgroundColor: colors.surface, borderRadius: 12, padding: 14,
      alignItems: "center", borderWidth: 1, borderColor: colors.border,
    },
    genderBtnActive: { borderColor: colors.primary, backgroundColor: "rgba(168,85,247,0.10)" },
    genderText: { color: colors.textMuted, fontWeight: "600", fontSize: 15 },
    genderTextActive: { color: colors.primary },
    link: { marginTop: 20, alignItems: "center" },
    linkText: { color: colors.textMuted, fontSize: 14 },
  });
