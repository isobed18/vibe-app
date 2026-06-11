import React, { useState } from "react";
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet,
  KeyboardAvoidingView, Platform,
} from "react-native";
import { Link } from "expo-router";
import { useAuth } from "../../src/context/AuthContext";
import { useSettings } from "../../src/context/SettingsContext";
import { useToast } from "../../src/context/ToastContext";
import { Button } from "../../src/components/ui/Button";

export default function LoginScreen() {
  const { login } = useAuth();
  const { colors } = useSettings();
  const { showToast } = useToast();
  const s = getStyles(colors);
  
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  const handleLogin = async () => {
    if (!email || !password) {
      showToast({ message: "Fill in all fields", variant: "info" });
      return;
    }
    try {
      setLoading(true);
      await login(email.trim().toLowerCase(), password);
    } catch (err: any) {
      showToast({
        title: "Login failed",
        message: err.response?.data?.detail ?? "Something went wrong",
        variant: "error",
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <KeyboardAvoidingView style={s.container} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <View style={s.inner}>
        <Text style={s.logo}>vibe ✨</Text>
        <Text style={s.tagline}>Outfit competitions, weekly vibes</Text>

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
          placeholder="Password"
          placeholderTextColor={colors.textMuted}
          secureTextEntry
          value={password}
          onChangeText={setPassword}
        />

        <Button title="Log in" onPress={handleLogin} loading={loading} style={{ marginTop: 4 }} />

        <Link href="/(auth)/register" asChild>
          <TouchableOpacity style={s.link}>
            <Text style={s.linkText}>Don't have an account? <Text style={{ color: colors.primary }}>Sign up</Text></Text>
          </TouchableOpacity>
        </Link>
      </View>
    </KeyboardAvoidingView>
  );
}

const getStyles = (colors: any) =>
  StyleSheet.create({
    container: { flex: 1, backgroundColor: colors.bg },
    inner: { flex: 1, justifyContent: "center", paddingHorizontal: 28 },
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
    link: { marginTop: 20, alignItems: "center" },
    linkText: { color: colors.textMuted, fontSize: 14 },
  });
